"""正向代理：保存、校验、启停与配置预览。

正向代理与反向代理共用 ``http`` 块里的 ``server``，但字段简单得多：
监听地址、DNS 解析器、黑白名单、basic auth。配置生成逻辑在
:meth:`app.nginx.builder.ConfBuilder.build_forward_block`。

``forward`` 是 Python 版新增的表；Java 版旧库可以直接打开（多出一张空表），
但 Java 版不认识这些数据，请以 Python 版为准。
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from .. import listen as listen_mod
from ..ids import next_id
from ..jsonutil import dumps, to_dict
from ..nginx.ast import NgxDumper
from ..nginx.builder import (
    FORWARD_DEFAULT_ACCESS_LOG,
    FORWARD_DEFAULT_ERROR_LOG,
    FORWARD_DEFAULT_RESOLVER,
    ConfBuilder,
    ConfExt,
)
from ..nginx.utils import handle_conf
from ..repo import Repo
from ..serialize import row_to_json
from . import params as params_service

MAX_NAME = 60


def _default_name(listen: str) -> str:
    """名称留空时用监听地址生成一个可读的默认名，避免列表里出现空白项。"""
    return f"正向代理 {listen}".strip()[:MAX_NAME]


class ForwardError(Exception):
    """字段不合法；API 层统一转成 ``err(msg)``。"""


# ---------------------------------------------------------------- 查询
def list_all(conn: Connection) -> list[dict]:
    return [row_to_json("forward", row) for row in Repo(conn).forwards()]


def page(
    conn: Connection,
    curr: int,
    limit: int,
    keywords: str | None = None,
) -> dict:
    curr = max(1, int(curr or 1))
    limit = max(1, min(int(limit or 10), 200))
    keyword = str(keywords or "").strip()
    clause = None
    if keyword:
        like = f"%{keyword}%"
        clause = or_(
            T.forward.c.name.like(like),
            T.forward.c.listen.like(like),
            T.forward.c.resolver.like(like),
            T.forward.c.descr.like(like),
        )
    count_stmt = select(func.count()).select_from(T.forward)
    rows_stmt = (
        select(T.forward)
        .order_by(T.forward.c.seq.desc())
        .limit(limit)
        .offset((curr - 1) * limit)
    )
    if clause is not None:
        count_stmt = count_stmt.where(clause)
        rows_stmt = rows_stmt.where(clause)
    total = conn.execute(count_stmt).scalar_one()
    records = [
        row_to_json("forward", dict(row))
        for row in conn.execute(rows_stmt).mappings()
    ]
    return {"count": total, "curr": curr, "limit": limit, "records": records}


def detail(conn: Connection, id_: str) -> dict | None:
    row = Repo(conn).by_id(T.forward, id_)
    if row is None:
        return None
    payload = row_to_json("forward", row)
    payload["listenJson"] = listen_mod.listen_json_of(row, "forward")
    return payload


# ---------------------------------------------------------------- 校验
_INJECT = "\r\n;{}"
_HOST_RE = re.compile(r"^[0-9A-Za-z.\-_]+$")
_V4_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")
_V6_RE = re.compile(r"^[0-9a-fA-F:]+$")


def _flag(value: Any, default: bool) -> str:
    if value is None or str(value).strip() == "":
        return "true" if default else "false"
    return "false" if str(value).strip().lower() in {"0", "false", "no", "off"} else "true"


def _integer(value: Any, label: str, default: int, minimum: int, maximum: int) -> str:
    text = str(value).strip() if value is not None else ""
    if not text:
        return str(default)
    try:
        number = int(text)
    except (TypeError, ValueError) as exc:
        raise ForwardError(f"{label}必须是整数") from exc
    if number < minimum or number > maximum:
        raise ForwardError(f"{label}需在 {minimum}–{maximum} 之间")
    return str(number)


def _clean(value: Any, label: str, *, required: bool = False) -> str:
    text = "" if value is None else str(value).strip()
    if required and not text:
        raise ForwardError(f"请填写{label}")
    if any(char in text for char in _INJECT):
        raise ForwardError(f"{label}不能包含换行、分号或花括号")
    return text


def _validate_listen(value: str) -> str:
    """监听地址支持 ``3128`` / ``0.0.0.0:3128`` / ``[::]:3128`` / 端口范围与逗号分隔。"""
    if not value:
        raise ForwardError("请填写监听端口")
    for part in value.split(","):
        token = part.strip()
        if not token:
            raise ForwardError("监听端口格式不正确，示例：3128 或 0.0.0.0:3128")
        if token.startswith("["):
            end = token.find("]")
            if end < 0 or not _V6_RE.match(token[1:end]):
                raise ForwardError(f"监听地址「{token}」不是有效的 IPv6 地址")
            rest = token[end + 1 :]
            if not rest.startswith(":"):
                raise ForwardError("IPv6 监听需要写成 [::]:端口")
            port_text = rest[1:]
        elif ":" in token:
            host, _, port_text = token.rpartition(":")
            if not host or ":" in host or not _HOST_RE.match(host):
                raise ForwardError(f"监听地址「{token}」格式不正确")
        else:
            port_text = token

        for bound in port_text.split("-"):
            if not bound.isdigit() or not 1 <= int(bound) <= 65535:
                raise ForwardError("监听端口必须是 1-65535 之间的数字")
    return value


def _validate_resolver(value: str) -> str:
    """resolver 只接受 IP 与 ``ipv6=off`` 这类选项，避免把整段配置写进指令。"""
    if not value:
        raise ForwardError("请填写 DNS 解析服务器，例如 223.5.5.5 8.8.8.8")
    for token in value.split():
        if "=" in token:
            key, _, option = token.partition("=")
            if key not in {"ipv6", "valid", "status_zone"} or not option:
                raise ForwardError(f"DNS 选项「{token}」不受支持")
            continue
        if ":" in token:
            if not _V6_RE.match(token):
                raise ForwardError(f"DNS 地址「{token}」格式不正确")
        elif _V4_RE.match(token):
            if any(int(part) > 255 for part in token.split(".")):
                raise ForwardError(f"DNS 地址「{token}」格式不正确")
        else:
            raise ForwardError(f"DNS 地址「{token}」格式不正确；只支持 IP 地址")
    return value


def normalize(data: dict, *, allow_incomplete_acl: bool = False) -> dict:
    """把表单值收敛成可以直接落库的列。

    ``allow_incomplete_acl`` 仅用于配置预览：访问控制已开启但还没选名单时，
    预览先按未启用访问控制生成，避免整段预览报错消失；保存仍严格校验。
    """
    payload = to_dict(data)

    bindings = listen_mod.parse_bindings(payload.get("listen_json"))
    if bindings:
        listen_mod.check_bindings(bindings, "forward", False, False)
        payload.update(listen_mod.legacy_from_bindings(bindings, "forward", False, False))
        payload["listen_json"] = dumps(bindings)
    else:
        payload["listen_json"] = ""

    listen = _validate_listen(_clean(payload.get("listen"), "监听端口", required=True))

    # 名称只是列表标签，不参与 nginx 指令和配置文件名；留空时按监听地址自动命名
    name = _clean(payload.get("name"), "名称") or _default_name(listen)
    if len(name) > MAX_NAME:
        raise ForwardError(f"名称最多 {MAX_NAME} 个字符")

    resolver = _validate_resolver(
        _clean(payload.get("resolver"), "DNS 解析服务器") or FORWARD_DEFAULT_RESOLVER
    )

    deny_allow = _clean(payload.get("deny_allow") or "0", "访问控制")
    if deny_allow not in {"0", "1", "2", "3"}:
        raise ForwardError("访问控制类型只能是 0/1/2/3")

    deny_id = _clean(payload.get("deny_id"), "黑名单")
    allow_id = _clean(payload.get("allow_id"), "白名单")
    if deny_allow in {"1", "3"} and not deny_id:
        if allow_incomplete_acl:
            deny_allow = "0"
        else:
            raise ForwardError("请选择黑名单")
    if deny_allow in {"2", "3"} and not allow_id:
        if allow_incomplete_acl:
            deny_allow = "0"
        else:
            raise ForwardError("请选择白名单")
    if deny_allow not in {"1", "3"}:
        deny_id = ""
    if deny_allow not in {"2", "3"}:
        allow_id = ""

    enable = str(payload.get("enable") if payload.get("enable") is not None else "true").strip().lower()
    enable = "false" if enable in {"false", "0", "no", "off"} else "true"

    descr = str(payload.get("descr") or "").strip()
    password_id = _clean(payload.get("password_id"), "密码文件")
    params_json = _normalize_params(payload.get("forward_param_json"))
    locations_json = _normalize_locations(payload.get("location_json"))
    server_params_json = _normalize_params(payload.get("server_param_json"))

    resolver_valid = _integer(payload.get("resolver_valid"), "DNS 缓存时间", 30, 1, 86400)
    resolver_timeout = _integer(payload.get("resolver_timeout"), "DNS 超时", 5, 1, 60)
    connect_timeout = _integer(payload.get("connect_timeout"), "CONNECT 连接超时", 30, 1, 3600)
    data_timeout = _integer(payload.get("data_timeout"), "CONNECT 数据传输超时", 120, 1, 3600)
    next_tries = _integer(payload.get("next_tries"), "重试次数", 2, 1, 10)
    next_timeout = _integer(payload.get("next_timeout"), "重试超时", 10, 1, 60)
    http_version = _clean(payload.get("http_version") or "1.1", "HTTP 版本")
    if http_version not in {"1.0", "1.1"}:
        raise ForwardError("HTTP 版本只能是 1.0 或 1.1")

    allow_tokens = _clean(payload.get("connect_allow") or "443 80", "CONNECT 允许端口").replace(",", " ").split()
    for token in allow_tokens:
        if not token.isdigit() or not 1 <= int(token) <= 65535:
            raise ForwardError("CONNECT 允许端口必须是 1–65535 的数字")
    connect_allow = " ".join(allow_tokens) or "443 80"

    next_upstream = _clean(payload.get("next_upstream") or "error timeout http_502 http_503", "重试条件")
    if not re.fullmatch(r"[A-Za-z0-9_ -]+", next_upstream):
        raise ForwardError("重试条件含有不支持的字符")

    access_log = _clean(payload.get("access_log"), "访问日志") or FORWARD_DEFAULT_ACCESS_LOG
    error_log = _clean(payload.get("error_log"), "错误日志") or FORWARD_DEFAULT_ERROR_LOG

    result: dict[str, Any] = {
        "name": name,
        "listen": listen,
        "resolver": resolver,
        "descr": descr,
        "enable": enable,
        "deny_allow": deny_allow,
        "deny_id": deny_id,
        "allow_id": allow_id,
        "password_id": password_id,
        "forward_param_json": params_json,
        "location_json": locations_json,
        "server_param_json": server_params_json,
        "resolver_valid": resolver_valid,
        "resolver_ipv6_off": _flag(payload.get("resolver_ipv6_off"), True),
        "resolver_timeout": resolver_timeout,
        "reuseport": _flag(payload.get("reuseport"), True),
        "connect_enable": _flag(payload.get("connect_enable"), False),
        "connect_allow": connect_allow,
        "connect_timeout": connect_timeout,
        "data_timeout": data_timeout,
        "ssl_server_name": _flag(payload.get("ssl_server_name"), True),
        "http_version": http_version,
        "next_upstream": next_upstream,
        "next_tries": next_tries,
        "next_timeout": next_timeout,
        "access_log": access_log,
        "error_log": error_log,
        "listen_json": payload.get("listen_json") or "",
    }
    id_ = _clean(payload.get("id"), "id")
    if id_:
        result["id"] = id_
    return result


def _clean_params(value: Any) -> list[dict[str, Any]]:
    """校验前端参数行，返回清洗后的列表。"""
    if isinstance(value, str):
        rows = params_service.load_list(value)
    elif isinstance(value, list):
        rows = params_service.load_list(dumps(value))
    else:
        rows = []

    cleaned: list[dict[str, Any]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        if name != "__raw__" and not re.fullmatch(r"[A-Za-z0-9_]+", name):
            raise ForwardError(f"参数名「{name}」格式不正确")
        raw_value = str(item.get("value") or "")
        if name != "__raw__" and ("\r" in raw_value or "\n" in raw_value):
            raise ForwardError(f"参数「{name}」的值不能包含换行")
        cleaned.append(
            {
                "name": name,
                "value": raw_value.strip() if name != "__raw__" else raw_value,
                "position": 1 if str(item.get("position") or "0").strip() == "1" else 0,
            }
        )
    return cleaned


def _normalize_params(value: Any) -> str:
    """校验前端参数行并存成紧凑 JSON；正向代理参数最终写入 location 块。"""
    return dumps(_clean_params(value))


def _normalize_locations(value: Any) -> str:
    """正向代理的多条 location：路径、proxy_pass、各自的参数表。"""
    if not value:
        return ""
    if isinstance(value, str):
        rows = params_service.load_list(value)
    elif isinstance(value, list):
        rows = params_service.load_list(dumps(value))
    else:
        rows = []
    if not rows:
        return ""

    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(rows, start=1):
        if not isinstance(item, dict):
            continue
        path = _clean(item.get("path"), f"第 {index} 条代理路径")
        if not path:
            raise ForwardError(f"第 {index} 条代理路径不能为空")
        if not (path.startswith("/") or path.startswith("~")):
            raise ForwardError(f"代理路径「{path}」需以 / 开头（或用 ~ 表示正则）")
        if any(char.isspace() for char in path):
            raise ForwardError(f"代理路径「{path}」不能包含空格")
        if path in seen:
            raise ForwardError(f"代理路径「{path}」重复")
        seen.add(path)

        raw_proxy_pass = item.get("proxyPass")
        if raw_proxy_pass is None:
            raw_proxy_pass = item.get("proxy_pass")
        proxy_pass = _clean(raw_proxy_pass, f"代理路径「{path}」的 proxy_pass", required=True)
        cleaned.append(
            {
                "path": path,
                "proxyPass": proxy_pass,
                "params": _clean_params(item.get("params")),
            }
        )
    if not cleaned:
        raise ForwardError("至少需要一条代理路径")
    return dumps(cleaned)


def _exists(conn: Connection, table, id_: str, label: str) -> None:  # noqa: ANN001
    if id_ and Repo(conn).by_id(table, id_) is None:
        raise ForwardError(f"选择的{label}不存在，请刷新后重试")


def _validate_refs(conn: Connection, payload: dict) -> None:
    _exists(conn, T.deny_allow, payload.get("deny_id") or "", "黑名单")
    _exists(conn, T.deny_allow, payload.get("allow_id") or "", "白名单")
    _exists(conn, T.password, payload.get("password_id") or "", "密码文件")


def _validate_unique(conn: Connection, payload: dict) -> None:
    for row in Repo(conn).forwards():
        if str(row.get("id")) == str(payload.get("id")):
            continue
        if str(row.get("listen") or "").strip() == payload["listen"]:
            raise ForwardError("该监听地址已被另一条正向代理使用")


# ---------------------------------------------------------------- 写入
def save(conn: Connection, data: dict) -> str:
    payload = normalize(data)
    _validate_refs(conn, payload)
    _validate_unique(conn, payload)

    if not payload.get("id"):
        payload["seq"] = next_id()
    return dbops.insert_or_update(conn, T.forward, payload)


def delete(conn: Connection, id_: str) -> None:
    dbops.delete_by_id(conn, T.forward, id_)


def set_enable(conn: Connection, id_: str, enable: Any) -> None:
    value = str(enable).strip().lower() in {"true", "1", "yes", "on"}
    dbops.update_row(conn, T.forward, id_, {"enable": "true" if value else "false"})


# ---------------------------------------------------------------- 端口检测
def test_ports(conn: Connection) -> dict[str, Any]:
    """检测正向代理监听端口是否被其他进程占用（nginx 自身监听忽略）。"""
    from . import server as server_service

    targets = server_service.rows_to_targets(Repo(conn).all(T.forward))
    return server_service.check_targets(targets)


# ---------------------------------------------------------------- 预览
def preview(conn: Connection, data: dict) -> dict:
    """生成未保存配置的 server 块（不写库、不落地）。"""
    payload = normalize(data, allow_incomplete_acl=True)
    _validate_refs(conn, payload)

    row: dict[str, Any] = {column: None for column in T.forward.c.keys()}
    row.update(payload)
    row["id"] = payload.get("id") or "preview-forward"

    conf_ext = ConfExt()
    builder = ConfBuilder(Repo(conn))
    block = builder.build_forward_block(row, conf_ext)
    conf = handle_conf(NgxDumper().dump_block(block)) or ""
    decompose = Repo(conn).is_decompose()
    return {
        "conf": conf,
        "files": [{"name": item.name, "conf": item.conf} for item in conf_ext.file_list],
        "decompose": decompose,
        "fileName": (
            ConfBuilder.forward_file_name(payload.get("listen")) if decompose else "nginx.conf"
        ),
    }
