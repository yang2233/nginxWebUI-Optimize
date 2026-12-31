"""反向代理（server + location）服务，移植 ``ServerService``。"""

from __future__ import annotations

import json
import re
import socket
from pathlib import Path
from typing import Any

import psutil
from sqlalchemy import Integer, String, and_, cast, func, or_, select
from sqlalchemy.engine import Connection

from .. import capabilities
from .. import dbops
from .. import listen as listen_mod
from .. import tables as T
from ..config import Settings
from ..ids import next_id
from ..jsonutil import loads, to_dict
from ..nginx.builder import ConfBuilder, RAW_PARAM
from ..nginx.parser import Block, arg_text, parse
from ..repo import Repo
from ..serialize import row_to_json
from . import cert as cert_service
from . import host_env
from . import params as params_service

MSG_NO_CONTENT = "参数内容为空"


def _host_cert_paths(server: dict, settings: Settings | None = None) -> dict:
    """宿主机直连模式下把证书引用统一为宿主机可见路径。"""
    if not host_env.enabled(settings):
        return server
    result = dict(server)
    for field in ("pem", "key"):
        value = str(result.get(field) or "").strip()
        if value:
            result[field] = host_env.app_host_path(value, settings)
    return result


def _host_location_paths(location: dict, settings: Settings | None = None) -> dict:
    """宿主机直连模式下把静态站点 root / alias 路径统一为宿主机可见路径。"""
    if not host_env.enabled(settings):
        return location
    result = dict(location)
    value = str(result.get("root_path") or "").strip()
    if value:
        result["root_path"] = host_env.app_host_path(value, settings)
    return result


class PortConflict(Exception):
    """跳转 HTTPS 的端口与监听端口冲突。"""


def _ports(value: Any) -> list[str]:
    text = str(value or "").strip()
    if not text:
        return []
    result: list[str] = []
    for part in text.split(","):
        part = part.strip()
        if ":" in part:
            part = part.rsplit(":", 1)[1].strip()
        if part:
            result.append(part)
    return result


def _flag(value: Any, default: bool = True) -> str:
    if value is None or str(value).strip() == "":
        return "true" if default else "false"
    return "false" if str(value).strip().lower() in {"0", "false", "no", "off"} else "true"


def _clean_log(value: Any, label: str) -> str:
    """日志字段只接受单条指令内容，不允许注入分号或配置块。"""
    text = str(value or "").strip()
    if any(char in text for char in ";{}"):
        raise ValueError(f"{label}不能包含分号或花括号")
    return text


def page(
    conn: Connection,
    curr: int,
    limit: int,
    keywords: str | None,
    enable: str | None = "all",
    proxy_type: str | None = None,
) -> dict:
    conditions = []
    if keywords:
        keyword = f"%{keywords.strip()}%"
        location_server_ids = select(T.location.c.server_id).where(
            or_(
                T.location.c.descr.like(keyword),
                T.location.c.value.like(keyword),
                T.location.c.path.like(keyword),
            )
        )
        conditions.append(
            or_(
                T.server.c.descr.like(keyword),
                T.server.c.server_name.like(keyword),
                T.server.c.listen.like(keyword),
                T.server.c.id.in_(location_server_ids),
            )
        )

    # enable 列历史值混用 "1"/"true"，统一按小写字符串判断
    if enable in {"0", "1"}:
        enabled = func.lower(func.coalesce(cast(T.server.c.enable, String), "")).in_(
            ["1", "true", "yes", "on"]
        )
        conditions.append(enabled if enable == "1" else ~enabled)

    proxy_types = [part.strip() for part in str(proxy_type or "").split(",") if part.strip()]
    if proxy_types:
        conditions.append(T.server.c.proxy_type.in_(proxy_types))

    clause = and_(*conditions) if conditions else None
    count_stmt = select(func.count()).select_from(T.server)
    rows_stmt = select(T.server).order_by(T.server.c.seq.desc()).limit(limit).offset((curr - 1) * limit)
    if clause is not None:
        count_stmt = count_stmt.where(clause)
        rows_stmt = rows_stmt.where(clause)

    total = conn.execute(count_stmt).scalar_one()
    rows = [dict(row) for row in conn.execute(rows_stmt).mappings()]
    upstreams = {str(item["id"]): str(item["name"] or "") for item in Repo(conn).all(T.upstream)}
    locations_by_server = _locations_by_server(conn, [str(row["id"]) for row in rows])
    records = [row_to_json("server", row) for row in rows]
    for record in records:
        items = _target_items(record, upstreams, locations_by_server.get(str(record.get("id")), []))
        record["targetItems"] = items
        record["targetSummary"] = _target_summary(items)
    return {
        "count": total,
        "curr": curr,
        "limit": limit,
        "records": records,
    }


def _locations_by_server(conn: Connection, server_ids: list[str]) -> dict[str, list[dict]]:
    """列表页一次性取当前页所有 location，避免每个 server 查一次。"""
    if not server_ids:
        return {}
    stmt = (
        select(T.location)
        .where(T.location.c.server_id.in_(server_ids))
        .order_by(cast(T.location.c.id, Integer).desc())
    )
    grouped: dict[str, list[dict]] = {}
    for row in conn.execute(stmt).mappings():
        item = dict(row)
        grouped.setdefault(str(item.get("server_id")), []).append(item)
    return grouped


def _target_items(
    server: dict,
    upstreams: dict[str, str],
    locations: list[dict],
) -> list[dict]:
    """列表里的匹配路径简略信息，前端按行展示。"""
    proxy_type = int(str(server.get("proxyType") or 0))
    if proxy_type != 0:
        name = upstreams.get(str(server.get("proxyUpstreamId") or ""), "")
        return [{"path": "TCP/UDP", "target": name or "未选择负载均衡", "type": proxy_type}]

    items: list[dict] = []
    for location in locations:
        path = str(location.get("path") or "/")
        location_type = int(str(location.get("type") or 0))
        if location_type == 0:
            target = str(location.get("value") or "未配置转发地址")
        elif location_type == 1:
            target = str(location.get("root_path") or "未配置静态目录")
        elif location_type == 2:
            name = upstreams.get(str(location.get("upstream_id") or ""), "")
            target = ("负载均衡 " + name).strip() or "未选择负载均衡"
        elif location_type == 4:
            target = "重定向 " + str(location.get("return_url") or "未配置地址")
        else:
            target = "空白 location"
        items.append({"path": path, "target": target, "type": location_type})
    return items


def _target_summary(items: list[dict]) -> str:
    """保留给旧接口/兼容展示的纯文本摘要。"""
    parts = [f"{item['path']} → {item['target']}" for item in items if item.get("target")]
    if not parts:
        return ""
    if len(parts) > 3:
        return "；".join(parts[:3]) + f" 等 {len(parts)} 个"
    return "；".join(parts)


def detail(conn: Connection, id_: str) -> dict | None:
    repo = Repo(conn)
    server = repo.by_id(T.server, id_)
    if server is None:
        return None

    locations = []
    for location in repo.locations(id_):
        locations.append(
            row_to_json(
                "location",
                location,
                extra={"locationParamJson": params_service.params_json(conn, "location_id", location["id"])},
            )
        )

    return {
        "server": _with_listen_json(row_to_json("server", server), server),
        "locationList": locations,
        "paramJson": params_service.params_json(conn, "server_id", id_),
    }


def _with_listen_json(payload: dict, row: dict) -> dict:
    kind = "http" if str(row.get("proxy_type") or 0).strip() == "0" else "stream"
    payload["listenJson"] = listen_mod.listen_json_of(row, kind)
    return payload


def preview(
    conn: Connection,
    server: dict,
    server_param_json: str | None,
    location_json: str | None,
    settings: Settings | None = None,
) -> dict:
    """生成未保存反向代理的配置预览（用于编辑弹窗里的实时预览）。"""
    repo = Repo(conn)
    server = _host_cert_paths(server, settings)
    ssl_on = str(server.get("ssl") or 0).strip().lower() in {"1", "true"}
    if ssl_on:
        health = cert_service.reference_health(conn, server.get("pem"), server.get("key"), settings)
        if health is not None and health["state"] in {"missing", "invalid"}:
            raise ValueError(f"SSL 证书不可用：{health['error']}。请重新选择证书或到「证书管理」修复证书文件")
    server_row = _preview_row(T.server, to_dict(server), "preview-server")
    _sanitize_preview_acl(server_row)
    if not str(server_row.get("listen") or "").strip():
        server_row["listen"] = "80"

    raw_locations = loads(location_json, [])
    if not isinstance(raw_locations, list):
        raw_locations = []

    location_rows: list[dict] = []
    location_params: dict[str, list[dict]] = {}
    for index, item in enumerate(raw_locations):
        if not isinstance(item, dict):
            continue
        location_id = f"preview-location-{index}"
        location = _preview_row(T.location, to_dict(item), location_id)
        location = _host_location_paths(location, settings)
        location_rows.append(location)
        location_params[location_id] = _preview_params(item.get("locationParamJson"), f"preview-lp-{index}")

    params = _preview_params(server_param_json, "preview-sp")
    decompose = str(repo.setting("decompose") or "").strip().lower() in {"1", "true"}
    return ConfBuilder(repo).build_preview(
        server_row,
        location_rows,
        params,
        location_params=location_params,
        decompose=decompose,
    )


def _sanitize_preview_acl(row: dict) -> None:
    """预览时访问控制已开启但名单未选全，先按未启用生成，避免出现空名单 include。"""
    mode = str(row.get("deny_allow") or "0").strip()
    deny_id = str(row.get("deny_id") or "").strip()
    allow_id = str(row.get("allow_id") or "").strip()
    if (mode in {"1", "3"} and not deny_id) or (mode in {"2", "3"} and not allow_id):
        row["deny_allow"] = "0"
        row["deny_id"] = ""
        row["allow_id"] = ""


def _preview_row(table, data: dict, id_: str) -> dict:  # noqa: ANN001
    row: dict = {key: None for key in table.c.keys()}
    for key, value in data.items():
        if key in row:
            row[key] = value
    for key, value in T.DEFAULTS.get(table.name, {}).items():
        if row.get(key) is None:
            row[key] = value
    row["id"] = id_
    return row


def _preview_params(raw_json: str | None, prefix: str) -> list[dict]:
    raw = loads(raw_json, [])
    if not isinstance(raw, list):
        return []
    rows = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            continue
        data = to_dict(item)
        row = _preview_row(T.param, data, f"{prefix}-{index}")
        row["name"] = data.get("name") or ""
        row["value"] = data.get("value") or ""
        rows.append(row)
    return rows


def _find_location_descr(old_locations: list[dict], new_location: dict) -> Any:
    for location in old_locations:
        same_path = str(location.get("path")) == str(new_location.get("path"))
        same_type = str(location.get("type")) == str(new_location.get("type"))
        if same_path and same_type:
            return location.get("descr")
    return None


def _delete_params_of_server(conn: Connection, server_id: str, location_ids: list[str]) -> None:
    clause = T.param.c.server_id == server_id
    if location_ids:
        clause = or_(clause, T.param.c.location_id.in_(location_ids))
    dbops.delete_where(conn, T.param, clause)


def save(
    conn: Connection,
    server: dict,
    server_param_json: str | None,
    location_json: str | None,
    settings: Settings | None = None,
) -> str:
    data = _host_cert_paths(to_dict(server), settings)
    try:
        proxy_type = int(str(data.get("proxy_type") or 0))
    except (TypeError, ValueError) as exc:
        raise ValueError("代理类型不正确") from exc
    if proxy_type not in {0, 1, 2}:
        raise ValueError("代理类型不正确")
    if proxy_type == 2:
        if not capabilities.stream_udp_supported():
            raise ValueError("当前 Windows 版 nginx 不支持 UDP 代理，请改用 TCP 或部署到 Linux 环境")
        if str(data.get("proxy_protocol") or "0").strip().lower() in {"1", "true"}:
            raise ValueError("UDP 代理不支持 PROXY protocol")
    # 前端始终提交布尔值；未提交时保留旧值（新记录按 DEFAULTS 关闭）
    if "reuseport" in data and data.get("reuseport") is not None:
        data["reuseport"] = _flag(data.get("reuseport"), True)
    data["proxy_type"] = str(proxy_type)
    if proxy_type != 0:
        # TCP / UDP 代理只保留 stream 需要的字段，清掉 HTTP 专用配置
        data["server_name"] = ""
        data["rewrite"] = "0"
        data["rewrite_listen"] = ""
        data["http_share"] = "0"
        data["http2"] = "0"
        data["password_id"] = ""
        data["def"] = "0"
        upstream_id = str(data.get("proxy_upstream_id") or "").strip()
        if not upstream_id:
            raise ValueError("请选择 TCP/UDP 负载均衡")
        upstream = Repo(conn).by_id(T.upstream, upstream_id)
        if upstream is None:
            raise ValueError("负载均衡不存在")
        if str(upstream.get("proxy_type") or 0) != "1":
            raise ValueError("TCP/UDP 代理需要选择 Stream 类型的负载均衡")
        data["proxy_upstream_id"] = upstream_id
        for key, label in (("access_log", "访问日志"), ("error_log", "错误日志")):
            if key in data:
                data[key] = _clean_log(data.get(key), label)
    _normalize_access(conn, data)
    _normalize_auth(conn, data)
    bindings = listen_mod.parse_bindings(data.get("listen_json"))
    if bindings:
        kind = "http" if proxy_type == 0 else "stream"
        rewrite_flag = str(data.get("rewrite") or 0).strip().lower() in {"1", "true"}
        share_flag = str(data.get("http_share") or 0).strip().lower() in {"1", "true"}
        listen_mod.check_bindings(bindings, kind, rewrite_flag, share_flag)
        if kind == "stream" and any(binding.get("udp") for binding in bindings):
            if not capabilities.stream_udp_supported():
                raise ValueError("当前 Windows 版 nginx 不支持 UDP 代理，请改用 TCP 或部署到 Linux 环境")
            if str(data.get("proxy_protocol") or "0").strip().lower() in {"1", "true"}:
                raise ValueError("UDP 代理不支持 PROXY protocol")
        data.update(listen_mod.legacy_from_bindings(bindings, kind, rewrite_flag, share_flag))
        data["listen_json"] = json.dumps(bindings, ensure_ascii=False, separators=(",", ":"))
    else:
        data["listen_json"] = ""
    _check_listen_ports(data.get("listen"), "监听端口")
    _check_listen_ports(data.get("rewrite_listen"), "HTTP 端口")
    listen_ports = _ports(data.get("listen"))
    http_ports = _ports(data.get("rewrite_listen"))
    rewrite = str(data.get("rewrite") or 0).strip().lower() in {"1", "true"}
    http_share = str(data.get("http_share") or 0).strip().lower() in {"1", "true"}
    if rewrite and not http_ports:
        raise PortConflict("请填写 HTTP 端口")
    if http_share and not http_ports:
        raise PortConflict("请填写 HTTP 端口")
    if http_ports and not rewrite and not http_share:
        raise PortConflict("请选择 HTTP 端口的用途：共用 server 或强制跳转 HTTPS")
    if http_ports and (rewrite or http_share) and set(listen_ports) & set(http_ports):
        raise PortConflict("HTTP 端口不能与监听端口相同")

    # 证书管理中存在记录但文件被移除/损坏时，禁止代理继续引用；导入的旧路径由上线预检兜底
    if proxy_type == 0 and str(data.get("ssl") or 0).strip().lower() in {"1", "true"}:
        pem_text = str(data.get("pem") or "").strip()
        key_text = str(data.get("key") or "").strip()
        if not pem_text or not key_text:
            raise ValueError("请选择 SSL 证书")
        health = cert_service.reference_health(conn, pem_text, key_text, settings)
        if health is not None and health["state"] in {"missing", "invalid"}:
            raise ValueError(
                f"SSL 证书不可用：{health['error']}。请到「证书管理」修复证书文件，或重新选择证书"
            )

    if not data.get("id"):
        data["seq"] = next_id()

    server_id = dbops.insert_or_update(conn, T.server, data)

    old_locations = Repo(conn).where(T.location, T.location.c.server_id == server_id)
    old_location_ids = [str(item["id"]) for item in old_locations]
    _delete_params_of_server(conn, server_id, old_location_ids)

    params = params_service.load_list(server_param_json)
    params_service.replace_params(conn, params, "server_id", server_id)

    if proxy_type == 0:
        dbops.delete_where(conn, T.location, T.location.c.server_id == server_id)
        # Repo.locations 按 id 倒序读取；反向插入后读出来才是提交时的顺序
        for location in reversed(_load_locations(location_json, settings)):
            location["server_id"] = server_id
            location["descr"] = _find_location_descr(old_locations, location)
            location_params = params_service.load_list(location.pop("location_param_json", None))
            location_id = dbops.insert_row(conn, T.location, location)
            params_service.replace_params(conn, location_params, "location_id", location_id)
    else:
        # TCP / UDP：不保存 location
        dbops.delete_where(conn, T.location, T.location.c.server_id == server_id)

    return server_id


def _normalize_access(conn: Connection, data: dict) -> None:
    """校验 server 级 IP 访问控制，并清掉当前模式用不到的名单 id。"""
    try:
        mode = int(str(data.get("deny_allow") or 0))
    except (TypeError, ValueError) as exc:
        raise ValueError("访问控制模式不正确") from exc
    if mode not in {0, 1, 2, 3}:
        raise ValueError("访问控制模式不正确")

    deny_id = str(data.get("deny_id") or "").strip()
    allow_id = str(data.get("allow_id") or "").strip()
    if mode in {1, 3} and not deny_id:
        raise ValueError("请选择黑名单")
    if mode in {2, 3} and not allow_id:
        raise ValueError("请选择白名单")
    if mode == 3 and deny_id == allow_id:
        raise ValueError("黑名单和白名单不能选择同一个名单")

    for id_, label in ((deny_id, "黑名单"), (allow_id, "白名单")):
        if id_ and Repo(conn).by_id(T.deny_allow, id_) is None:
            raise ValueError(f"{label}不存在")

    if mode not in {1, 3}:
        deny_id = ""
    if mode not in {2, 3}:
        allow_id = ""
    data["deny_allow"] = str(mode)
    data["deny_id"] = deny_id
    data["allow_id"] = allow_id


def _normalize_auth(conn: Connection, data: dict) -> None:
    """用户认证（basic auth）：引用的用户名单必须存在。"""
    password_id = str(data.get("password_id") or "").strip()
    if password_id and Repo(conn).by_id(T.password, password_id) is None:
        raise ValueError("用户账号不存在，请重新选择")
    data["password_id"] = password_id


def _check_listen_ports(value: Any, label: str) -> None:
    """端口必须是 1–65535 的数字（也允许 a-b 端口段），避免生成配置时才炸。"""
    for part in _ports(value):
        if re.fullmatch(r"\d+-\d+", part):
            start, end = (int(item) for item in part.split("-", 1))
            if 1 <= start <= 65535 and 1 <= end <= 65535:
                continue
        elif part.isdigit() and 1 <= int(part) <= 65535:
            continue
        raise ValueError(f"{label}「{part}」需为 1–65535 的数字")


def _load_locations(location_json: str | None, settings: Settings | None = None) -> list[dict]:
    raw = loads(location_json, [])
    if not isinstance(raw, list):
        return []
    result = []
    for item in raw:
        if isinstance(item, dict):
            data = to_dict(item)
            data.pop("id", None)
            data = _host_location_paths(data, settings)
            result.append(data)
    return result


def delete(conn: Connection, id_: str) -> None:
    for single in str(id_).split(","):
        if not single:
            continue
        dbops.delete_where(conn, T.server, T.server.c.id == single)
        dbops.delete_where(conn, T.location, T.location.c.server_id == single)


def set_enable(conn: Connection, id_: str, enable: Any) -> None:
    value = str(enable).strip().lower() in {"true", "1"}
    dbops.update_row(conn, T.server, id_, {"enable": "true" if value else "false"})


def _ssl_enabled(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true"}


def batch_set_cert(
    conn: Connection,
    ids: str | list[str],
    cert_id: str,
    settings: Settings | None = None,
) -> dict[str, int]:
    """批量替换选中反向代理的证书引用。

    只更新反向代理（``proxy_type=0``）且已开启 HTTPS 的记录；HTTP-only、
    TCP/UDP 以及不存在的 id 会跳过，其他配置字段保持不变。
    """
    if isinstance(ids, str):
        selected = [part.strip() for part in ids.split(",") if part.strip()]
    else:
        selected = [str(part).strip() for part in ids if str(part).strip()]
    selected = list(dict.fromkeys(selected))
    if not selected:
        raise ValueError("请选择要设置证书的反向代理")

    cert = Repo(conn).by_id(T.cert, str(cert_id or "").strip())
    if cert is None:
        raise ValueError("证书不存在，请刷新后重新选择")
    pem = str(cert.get("pem") or "").strip()
    key = str(cert.get("key") or "").strip()
    if not pem or not key:
        raise ValueError("所选证书尚未签发或缺少证书文件，请先到「证书管理」处理")

    health = cert_service.file_health(pem, key, settings)
    if health.get("state") != "ok":
        if health.get("state") == "missing":
            raise ValueError("所选证书文件缺失，请先到「证书管理」修复或重新选择")
        raise ValueError("所选证书文件无效，请先到「证书管理」修复或重新选择")

    rows = conn.execute(select(T.server).where(T.server.c.id.in_(selected))).mappings().all()
    if not rows:
        raise ValueError("所选反向代理不存在，请刷新后重试")

    eligible: list[str] = []
    for row in rows:
        raw_type = row.get("proxy_type")
        proxy_type = str(raw_type if raw_type is not None else "0").strip() or "0"
        if proxy_type == "0" and _ssl_enabled(row.get("ssl")):
            eligible.append(str(row["id"]))
    if not eligible:
        raise ValueError("所选反向代理均未开启 HTTPS，无需设置证书")

    for server_id in eligible:
        dbops.update_row(conn, T.server, server_id, {"pem": pem, "key": key})
    return {"updated": len(eligible), "skipped": len(selected) - len(eligible)}


def _normalize_host(host: Any) -> str | None:
    """把通配地址归一成 ``None``，其余去掉 IPv6 方括号和 scope。"""
    text = str(host or "").strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    text = text.split("%", 1)[0]
    if text in {"", "*", "0.0.0.0", "::"}:
        return None
    return text


def _parse_listen(value: Any) -> tuple[str | None, int] | None:
    """解析数据库里的 listen 值，返回 ``(host, port)``。

    支持 ``443``、``0.0.0.0:443``、``[::]:443``、``127.0.0.1:8080``、
    ``443 ssl http2``；端口范围只取起始端口，``unix:`` 监听直接忽略。
    """
    text = str(value or "").strip()
    if not text:
        return None

    token = text.split()[0]
    if token.startswith("unix:") or token.startswith("/"):
        return None

    if token.startswith("["):
        end = token.find("]")
        if end < 0:
            return None
        host = token[1:end]
        rest = token[end + 1 :]
        if not rest.startswith(":"):
            return None
        port_text = rest[1:]
    elif ":" in token:
        host, _, port_text = token.rpartition(":")
        host = host or None
    else:
        host, port_text = None, token

    port_text = port_text.split("-", 1)[0].split(",", 1)[0]
    try:
        port = int(port_text)
    except ValueError:
        return None
    if not 1 <= port <= 65535:
        return None
    return _normalize_host(host), port


def _host_matches(configured: str | None, actual: str | None) -> bool:
    """判断监听地址是否覆盖配置地址；通配地址匹配所有地址。"""
    config = _normalize_host(configured)
    real = _normalize_host(actual)
    return config is None or real is None or config == real


def rows_to_targets(
    rows: list[dict],
    proxy_types: set[str] | None = None,
) -> list[tuple[str, str | None, int, str]]:
    """把 server / forward 行转换成 ``(label, host, port, protocol)``，按端口+协议去重。"""
    targets: list[tuple[str, str | None, int, str]] = []
    seen: set[tuple[str, str | None, int, str]] = set()
    for row in rows:
        enabled = row.get("enable")
        if enabled is not None and str(enabled).strip().lower() in {"false", "0", "no", "off"}:
            continue
        if proxy_types is not None and str(row.get("proxy_type") or "0") not in proxy_types:
            continue
        raw = str(row.get("listen") or "").strip()
        parsed = _parse_listen(raw)
        if not parsed:
            continue
        host, port = parsed
        label = raw.split()[0] if raw else str(port)
        protocol = "udp" if str(row.get("proxy_type") or "0") == "2" else "tcp"
        key = (label, host, port, protocol)
        if key in seen:
            continue
        seen.add(key)
        targets.append((label, host, port, protocol))
    return targets


def _listen_targets(
    conn: Connection, proxy_types: set[str] | None = None
) -> list[tuple[str, str | None, int, str]]:
    """读取反向代理的监听端口，按端口去重；``proxy_types`` 为空时不限类型。"""
    return rows_to_targets(Repo(conn).all(T.server), proxy_types)


def _listening_sockets() -> list[tuple[str, int, int | None]]:
    """一次性读取本机 TCP 监听 socket，避免逐个端口 connect 造成阻塞。"""
    try:
        connections = psutil.net_connections(kind="inet")
    except (psutil.Error, OSError) as exc:
        raise RuntimeError(f"无法读取本机监听端口：{exc}") from exc

    result: list[tuple[str, int, int | None]] = []
    for conn in connections:
        if getattr(conn, "status", None) != psutil.CONN_LISTEN:
            continue
        laddr = getattr(conn, "laddr", None)
        if not laddr:
            continue
        ip = getattr(laddr, "ip", None)
        port = getattr(laddr, "port", None)
        if ip is None and isinstance(laddr, (tuple, list)) and len(laddr) >= 2:
            ip, port = laddr[0], laddr[1]
        if ip is None or port is None:
            continue
        result.append((str(ip), int(port), getattr(conn, "pid", None)))
    return result


def _udp_listening_sockets() -> list[tuple[str, int, int | None]]:
    """读取本机已绑定的 UDP socket（stream UDP 代理端口检测用）。"""
    try:
        connections = psutil.net_connections(kind="inet")
    except (psutil.Error, OSError) as exc:
        raise RuntimeError(f"无法读取本机监听端口：{exc}") from exc

    result: list[tuple[str, int, int | None]] = []
    for conn in connections:
        if getattr(conn, "type", None) != socket.SOCK_DGRAM:
            continue
        laddr = getattr(conn, "laddr", None)
        if not laddr:
            continue
        ip = getattr(laddr, "ip", None)
        port = getattr(laddr, "port", None)
        if ip is None and isinstance(laddr, (tuple, list)) and len(laddr) >= 2:
            ip, port = laddr[0], laddr[1]
        if ip is None or port is None:
            continue
        result.append((str(ip), int(port), getattr(conn, "pid", None)))
    return result


def _process_snapshot() -> tuple[dict[int, str], set[int]]:
    """返回 pid -> 进程名，以及 nginx 进程 pid 集合（用于忽略自身占用）。"""
    names: dict[int, str] = {}
    nginx_pids: set[int] = set()
    try:
        processes = psutil.process_iter(["pid", "name"])
    except psutil.Error:
        return names, nginx_pids

    for proc in processes:
        try:
            info = proc.info
            pid = int(info["pid"])
            name = str(info.get("name") or "")
        except (psutil.Error, KeyError, TypeError, ValueError):
            continue
        names[pid] = name
        if "nginx" in name.lower():
            nginx_pids.add(pid)
    return names, nginx_pids


def check_targets(targets: list[tuple]) -> dict[str, Any]:
    """检测给定监听目标是否被其他进程占用；支持 TCP/UDP，nginx 自身监听自动忽略。"""
    normalized: list[tuple[str, str | None, int, str]] = []
    for target in targets:
        if len(target) >= 4:
            label, host, port, protocol = target[:4]
        else:
            label, host, port = target[:3]
            protocol = "tcp"
        normalized.append((label, host, int(port), str(protocol or "tcp")))

    tcp_listeners: list[tuple[str, int, int | None]] | None = None
    udp_listeners: list[tuple[str, int, int | None]] | None = None
    candidates: list[tuple[str, str, int, int | None, str]] = []
    seen: set[tuple[str, str, int, int | None, str]] = set()
    for label, host, port, protocol in normalized:
        if protocol == "udp":
            if udp_listeners is None:
                udp_listeners = _udp_listening_sockets()
            listeners = udp_listeners
        else:
            if tcp_listeners is None:
                tcp_listeners = _listening_sockets()
            listeners = tcp_listeners
        for ip, listen_port, pid in listeners:
            if listen_port != port or not _host_matches(host, ip):
                continue
            key = (label, ip, listen_port, pid, protocol)
            if key in seen:
                continue
            seen.add(key)
            candidates.append(key)

    if not candidates:
        return {"checked": [label for label, _host, _port, _protocol in normalized], "occupied": [], "ignored": 0}

    process_names, nginx_pids = _process_snapshot()
    occupied: list[dict[str, Any]] = []
    ignored: set[tuple[str, str, int, int | None]] = set()
    for label, ip, listen_port, pid, protocol in candidates:
        if pid is not None and pid in nginx_pids:
            ignored.add((protocol, ip, listen_port, pid))
            continue
        occupied.append(
            {
                "listen": label,
                "address": f"{ip}:{listen_port}" + ("/udp" if protocol == "udp" else ""),
                "pid": pid,
                "process": process_names.get(pid or -1) or "未知进程",
            }
        )

    return {
        "checked": [label for label, _host, _port, _protocol in normalized],
        "occupied": occupied,
        "ignored": len(ignored),
    }


def test_ports(conn: Connection, proxy_types: set[str] | None = None) -> dict[str, Any]:
    """检测反向代理监听端口是否被其他进程占用。

    使用 ``psutil.net_connections`` 一次性读取监听表，而不是逐个端口
    ``socket.create_connection``；同时忽略当前 nginx 自己的监听 socket，
    避免 nginx 已运行时把所有端口都报成冲突。
    """
    targets = _listen_targets(conn) if proxy_types is None else _listen_targets(conn, proxy_types)
    return check_targets(targets)


# ---------------------------------------------------------------- 从 nginx.conf 导入
_QUOTE_ARG = re.compile(r"""[\s;{}#'"]""")


def _arg_text(args: list[str]) -> str:
    """把解析后的参数拼回文本；含空格的参数补双引号。"""
    parts: list[str] = []
    for arg in args:
        if arg == "":
            parts.append('""')
        elif _QUOTE_ARG.search(arg):
            parts.append('"' + arg.replace("\\", "\\\\").replace('"', '\\"') + '"')
        else:
            parts.append(arg)
    return " ".join(parts)


def _entry_text(entry: Any) -> str:
    return arg_text(entry)


def _entry_name(entry: Any) -> str:
    """第一个 token 的原文（map / location 的带引号 key 不能丢引号）。"""
    raw = getattr(entry, "raw_name", "")
    return raw or entry.name


def _dump_block(block: Block, level: int = 0) -> str:
    """把解析树里的块还原成可再次生成的文本（用于 if / limit_except 等）。"""
    pad = "  " * level
    head = _entry_name(block) + ((" " + _entry_text(block)) if block.args else "")
    lines = [f"{pad}{head} {{"]
    for child in block.children:
        if isinstance(child, Block):
            lines.append(_dump_block(child, level + 1))
        else:
            text = _entry_name(child) + ((" " + _entry_text(child)) if child.args else "")
            lines.append(f"{'  ' * (level + 1)}{text};")
    lines.append(f"{pad}}}")
    return "\n".join(lines)


def _simple_param(child: Any) -> dict:
    return {"name": _entry_name(child), "value": _entry_text(child), "position": 0}


def _raw_param(block: Block) -> dict:
    return {"name": RAW_PARAM, "value": _dump_block(block), "position": 0}


def _server_from_block(block: Block) -> tuple[dict, list[dict]]:
    server: dict[str, Any] = {"proxy_type": 0, "def": 0, "seq": next_id(), "ssl": 0, "http2": 0, "rewrite": 0}

    name_param = block.find_param("server_name")
    if name_param is not None:
        server["server_name"] = _arg_text(name_param.args)

    listens = [child for child in block.children if not isinstance(child, Block) and child.name == "listen"]
    primary = next((item for item in listens if item.args and "ssl" in item.args[1:]), None)
    if primary is None and listens:
        primary = listens[0]

    if primary is not None and primary.args:
        server["listen"] = primary.args[0]
        flags = set(primary.args[1:])
        if "ssl" in flags:
            server["ssl"] = 1
        if "http2" in flags:
            server["http2"] = 1
        if "default_server" in flags:
            server["def"] = 1
        if "proxy_protocol" in flags:
            server["proxy_protocol"] = 1

    params: list[dict] = []
    for child in block.children:
        if isinstance(child, Block):
            if child.name == "location":
                continue
            params.append(_raw_param(child))
            continue

        if child.name == "listen":
            if child is not primary:
                params.append(_simple_param(child))
            continue
        if child.name == "server_name":
            continue
        if child.name == "ssl_certificate":
            server.setdefault("pem", _arg_text(child.args))
            continue
        if child.name == "ssl_certificate_key":
            server.setdefault("key", _arg_text(child.args))
            continue
        if child.name == "ssl_ciphers":
            server["ssl_ciphers"] = _arg_text(child.args)
            continue
        if child.name == "ssl_protocols":
            server["protocols"] = _arg_text(child.args)
            continue
        if child.name == "ssl":
            if child.args and child.args[0] in {"on", "1"}:
                server["ssl"] = 1
            continue
        if child.name == "http2":
            if child.args and child.args[0] in {"on", "1"}:
                server["http2"] = 2
            continue

        params.append(_simple_param(child))

    return server, params


def _locations_from_block(block: Block) -> list[dict]:
    locations: list[dict] = []
    for loc in block.find_blocks("location"):
        item: dict[str, Any] = {"path": _entry_text(loc), "header": 0, "type": 3}

        proxy_pass = loc.find_param("proxy_pass")
        root = loc.find_param("root") or loc.find_param("alias")
        if proxy_pass is not None:
            item["type"] = 0
            item["value"] = _arg_text(proxy_pass.args)
        elif root is not None:
            item["type"] = 1
            item["root_type"] = root.name
            item["root_path"] = _arg_text(root.args)
            index_param = loc.find_param("index")
            if index_param is not None:
                item["root_page"] = _arg_text(index_param.args)

        params: list[dict] = []
        for child in loc.children:
            if isinstance(child, Block):
                params.append(_raw_param(child))
                continue
            if child.name == "proxy_pass":
                if item["type"] == 0:
                    continue
            elif child.name in {"root", "alias"}:
                if item["type"] == 1:
                    continue
            elif child.name == "index":
                if item["type"] == 1:
                    continue
            params.append(_simple_param(child))

        if params:
            item["location_param_json"] = json.dumps(params, ensure_ascii=False)
        locations.append(item)

    return _sort_locations(locations)


def _location_rank(path: str) -> tuple[int, int]:
    """nginx location 匹配优先级：= > ^~ > 正则 > 普通前缀 > @命名。"""
    text = path.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1].strip()
    if text.startswith("="):
        return 0, 0
    if text.startswith("^~"):
        return 1, len(text[2:].strip())
    if text.startswith("~*") or text.startswith("~"):
        return 2, 0
    if text.startswith("@"):
        return 4, 0
    return 3, len(text)


def _sort_locations(locations: list[dict]) -> list[dict]:
    """动态代理在前（按 nginx 匹配优先级），其他居中，静态代理最后。"""
    dynamic: list[tuple[int, dict]] = []
    other: list[dict] = []
    static: list[dict] = []
    for index, item in enumerate(locations):
        location_type = int(item.get("type") or 0)
        if location_type in (0, 2):
            dynamic.append((index, item))
        elif location_type == 1:
            static.append(item)
        else:
            other.append(item)

    def key(pair: tuple[int, dict]) -> tuple[int, int, int]:
        index, item = pair
        rank, length = _location_rank(str(item.get("path") or ""))
        # 普通前缀越长优先级越高；正则保持原配置顺序
        length_key = -length if rank in (1, 3) else 0
        return rank, length_key, index

    dynamic.sort(key=key)
    return [item for _, item in dynamic] + other + static


def _server_blocks(text: str) -> list:
    blocks: list = []
    for entry in parse(text):
        if isinstance(entry, Block):
            if entry.name == "server":
                blocks.append(entry)
            elif entry.name == "http":
                blocks.extend([child for child in entry.children if isinstance(child, Block) and child.name == "server"])
    return blocks


def _server_names(value: Any) -> frozenset[str]:
    parts = re.split(r"[\s,]+", str(value or "").strip().lower())
    return frozenset(part for part in parts if part)


def _server_signature(server: dict) -> tuple[frozenset[str], frozenset[str]]:
    return _server_names(server.get("server_name")), frozenset(_ports(server.get("listen")))


def _is_duplicate(server: dict, existing: list[tuple[frozenset[str], frozenset[str]]]) -> bool:
    names, ports = _server_signature(server)
    if not ports:
        return False
    for other_names, other_ports in existing:
        if not (ports & other_ports):
            continue
        if names & other_names:
            return True
        # 两边都没有 server_name 的默认 server 也视为冲突
        if not names and not other_names:
            return True
    return False


def _skip_info(server: dict, reason: str) -> dict:
    return {
        "name": str(server.get("server_name") or "未设置域名"),
        "listen": str(server.get("listen") or ""),
        "reason": reason,
    }


def import_from_texts(
    conn: Connection, texts: list[str], settings: Settings | None = None
) -> dict:
    """解析多份配置文本，追加导入其中的 server 块；重复的 listen + 域名跳过。"""
    existing = [_server_signature(row) for row in Repo(conn).all(T.server)]
    total = 0
    skipped: list[dict] = []
    for text in texts:
        for block in reversed(_server_blocks(text)):
            server, params = _server_from_block(block)
            if _is_duplicate(server, existing):
                skipped.append(_skip_info(server, "已存在相同监听端口和域名"))
                continue
            locations = _locations_from_block(block)
            save(
                conn,
                server,
                json.dumps(params, ensure_ascii=False),
                json.dumps(locations, ensure_ascii=False),
                settings,
            )
            existing.append(_server_signature(server))
            total += 1
    return {"count": total, "skipped": skipped}


def import_from_file(
    conn: Connection, nginx_path: str, settings: Settings | None = None
) -> dict:
    """对应 ``ServerService.importServer``：追加导入顶层与 http 块内的 server。"""
    text = Path(nginx_path).read_text(encoding="utf-8", errors="replace")
    return import_from_texts(conn, [text], settings)
