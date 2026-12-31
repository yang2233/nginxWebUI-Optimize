"""IP 黑白名单：名单维护、全局访问控制与引用保护。"""

from __future__ import annotations

import ipaddress
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..jsonutil import to_dict
from ..repo import Repo
from ..serialize import row_to_json
from . import settings as settings_service

MODES = {0: "不限制", 1: "黑名单", 2: "白名单", 3: "黑白名单"}
MSG_BAD_IP = "不是有效的 IP 或 CIDR"
MSG_NAME_REQUIRED = "名单名称不能为空"
MSG_NAME_REPEAT = "名单名称重复"
MSG_IN_USE = "名单正在被使用，不能删除"


def _normalize_ip_text(value: str) -> str:
    lines = [line.strip() for line in value.splitlines() if line.strip()]
    if not lines:
        raise ValueError("请至少填写一个 IP 或 CIDR")

    seen: dict[str, None] = {}
    for line in lines:
        try:
            ipaddress.ip_network(line, strict=False)
        except ValueError as exc:
            raise ValueError(f"「{line}」{MSG_BAD_IP}") from exc
        seen.setdefault(line, None)
    return "\n".join(seen)


def list_all(conn: Connection) -> list[dict]:
    access_map = access(conn)
    counts, applications = _usage_and_applications(conn, access_map)
    rows = []
    for row in Repo(conn).all(T.deny_allow):
        row_id = str(row.get("id"))
        item = row_to_json("deny_allow", row)
        item["usage"] = counts.get(row_id, 0)
        item["areas"] = applications.get(row_id, [])
        item["applyHttp"] = _list_role(access_map["http"], row_id)
        item["applyStream"] = _list_role(access_map["stream"], row_id)
        rows.append(item)
    return rows


def _settings_map(conn: Connection) -> dict[str, str | None]:
    values: dict[str, str | None] = {}
    # Repo.all 默认按 id 倒序；重复 key 取最新一条，与 first() 一致
    for row in Repo(conn).all(T.setting):
        values.setdefault(str(row.get("key")), row.get("value"))
    return values


def _list_role(setting: dict[str, Any], row_id: str) -> int:
    if str(setting.get("denyId") or "") == row_id:
        return 1
    if str(setting.get("allowId") or "") == row_id:
        return 2
    return 0


def _usage_and_applications(
    conn: Connection,
    access_map: dict[str, dict[str, Any]],
) -> tuple[dict[str, int], dict[str, list[str]]]:
    """一次扫描 server / forward，同时得到引用计数和应用区域标签。"""
    counts: dict[str, int] = {}
    applications: dict[str, list[str]] = {}

    def add(row_id: str, label: str | None = None) -> None:
        if not row_id:
            return
        counts[row_id] = counts.get(row_id, 0) + 1
        if label:
            items = applications.setdefault(row_id, [])
            if label not in items:
                items.append(label)

    for key, label in (("http", "HTTP 全局"), ("stream", "Stream 全局")):
        setting = access_map[key]
        mode = int(setting.get("mode") or 0)
        deny_id = str(setting.get("denyId") or "")
        allow_id = str(setting.get("allowId") or "")
        if mode in {1, 3} and deny_id:
            add(deny_id, f"{label} · 黑名单")
        if mode in {2, 3} and allow_id:
            add(allow_id, f"{label} · 白名单")

    for server in Repo(conn).all(T.server):
        server_id = str(server.get("id") or "")
        names = str(server.get("server_name") or "").split()
        name = names[0] if names else f"server {server_id[:6]}"
        mode = int(server.get("deny_allow") or 0)
        if mode in {1, 3}:
            add(str(server.get("deny_id") or ""), f"反向代理 {name} · 黑名单")
        if mode in {2, 3}:
            add(str(server.get("allow_id") or ""), f"反向代理 {name} · 白名单")

    for forward in Repo(conn).all(T.forward):
        name = str(forward.get("name") or "") or "未命名"
        mode = int(forward.get("deny_allow") or 0)
        if mode in {1, 3}:
            add(str(forward.get("deny_id") or ""), f"正向代理 {name} · 黑名单")
        if mode in {2, 3}:
            add(str(forward.get("allow_id") or ""), f"正向代理 {name} · 白名单")

    return counts, applications


def _reference_counts(conn: Connection) -> dict[str, int]:
    counts, _ = _usage_and_applications(conn, access(conn))
    return counts


def save(conn: Connection, deny_allow: dict) -> str:
    data = to_dict(deny_allow)
    name = str(data.get("name") or "").strip()
    if not name:
        raise ValueError(MSG_NAME_REQUIRED)
    data["name"] = name
    data["descr"] = str(data.get("descr") or "").strip()

    existing = conn.execute(
        select(T.deny_allow.c.id).where(
            T.deny_allow.c.name == name,
            T.deny_allow.c.id != str(data.get("id") or ""),
        )
    ).first()
    if existing is not None:
        raise ValueError(MSG_NAME_REPEAT)

    ip_text = str(data.get("ip") or "")
    data["ip"] = _normalize_ip_text(ip_text)
    row_id = dbops.insert_or_update(conn, T.deny_allow, data)

    # 新增/编辑窗口里的「应用区域」：HTTP / Stream 全局。
    # 老接口没有这两个字段时保持原绑定不变。
    for kind, key in (("http", "apply_http"), ("stream", "apply_stream")):
        if key not in data:
            continue
        role = int(data.get(key) or 0)
        if role not in {0, 1, 2}:
            raise ValueError("应用方式不正确")
        _set_global_role(conn, kind, row_id, role)

    return row_id


def _set_global_role(conn: Connection, kind: str, list_id: str, role: int) -> None:
    """把一个名单绑定为 HTTP / Stream 全局的黑名单或白名单。

    保留另一个角色已有的名单，从而自动组成「黑白名单」模式。
    """
    setting = access(conn)[kind]
    deny_id = str(setting.get("denyId") or "")
    allow_id = str(setting.get("allowId") or "")

    if role == 1:
        deny_id = list_id
        if allow_id == list_id:
            allow_id = ""
    elif role == 2:
        allow_id = list_id
        if deny_id == list_id:
            deny_id = ""
    else:
        if deny_id == list_id:
            deny_id = ""
        if allow_id == list_id:
            allow_id = ""

    mode = 3 if deny_id and allow_id else 1 if deny_id else 2 if allow_id else 0
    if kind == "http":
        keys = ("denyAllow", "denyId", "allowId")
    else:
        keys = ("denyAllowStream", "denyIdStream", "allowIdStream")
    settings_service.set_value(conn, keys[0], str(mode))
    settings_service.set_value(conn, keys[1], deny_id)
    settings_service.set_value(conn, keys[2], allow_id)


def detail(conn: Connection, id_: str) -> dict | None:
    row = Repo(conn).by_id(T.deny_allow, id_)
    return row_to_json("deny_allow", row) if row is not None else None


def delete(conn: Connection, id_: str) -> None:
    if _reference_counts(conn).get(str(id_), 0) > 0:
        raise ValueError(MSG_IN_USE)
    dbops.delete_by_id(conn, T.deny_allow, id_)


def access(conn: Connection) -> dict[str, dict[str, Any]]:
    values = _settings_map(conn)
    return {
        "http": {
            "mode": int(values.get("denyAllow") or 0),
            "denyId": values.get("denyId") or "",
            "allowId": values.get("allowId") or "",
        },
        "stream": {
            "mode": int(values.get("denyAllowStream") or 0),
            "denyId": values.get("denyIdStream") or "",
            "allowId": values.get("allowIdStream") or "",
        },
    }


def set_access(
    conn: Connection,
    kind: str,
    mode: int,
    deny_id: str = "",
    allow_id: str = "",
) -> dict[str, Any]:
    if kind not in {"http", "stream"}:
        raise ValueError("访问控制范围不正确")
    mode = int(mode)
    if mode not in MODES:
        raise ValueError("访问控制模式不正确")

    deny_id = str(deny_id or "").strip()
    allow_id = str(allow_id or "").strip()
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

    if kind == "http":
        keys = ("denyAllow", "denyId", "allowId")
    else:
        keys = ("denyAllowStream", "denyIdStream", "allowIdStream")
    settings_service.set_value(conn, keys[0], str(mode))
    settings_service.set_value(conn, keys[1], deny_id)
    settings_service.set_value(conn, keys[2], allow_id)
    return access(conn)[kind]
