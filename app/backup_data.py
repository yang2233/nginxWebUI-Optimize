"""数据库配置导出的共享数据结构、校验和事务内应用逻辑。"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.engine import Connection

from . import dbops
from . import tables as T
from .services import deny_allow as deny_service

MAX_IMPORT_BYTES = 20 * 1024 * 1024

EXPORT_TABLES = {
    "basic": T.basic,
    "http": T.http,
    "stream": T.stream,
    "server": T.server,
    "location": T.location,
    "param": T.param,
    "forward": T.forward,
    "upstream": T.upstream,
    "upstreamServer": T.upstream_server,
    "template": T.template,
    "cert": T.cert,
    "denyAllow": T.deny_allow,
    "password": T.password,
    "www": T.www,
}


def capture(conn: Connection) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "version": 1,
        "exportedAt": datetime.now().isoformat(timespec="seconds"),
    }
    for key, table in EXPORT_TABLES.items():
        payload[key] = [dict(row) for row in conn.execute(select(table)).mappings().all()]
    payload["accessControl"] = deny_service.access(conn)
    return payload


def validate(payload: Any) -> None:
    if not isinstance(payload, dict) or not isinstance(payload.get("version"), int):
        raise ValueError("不是本系统导出的配置文件")
    unknown = [
        key
        for key in payload
        if key not in EXPORT_TABLES and key not in {"version", "exportedAt", "accessControl"}
    ]
    if unknown:
        raise ValueError("配置文件包含未知配置段：" + ", ".join(unknown[:5]))
    missing = [key for key in EXPORT_TABLES if key not in payload]
    if missing:
        raise ValueError("配置文件缺少配置段：" + ", ".join(missing[:5]))
    access_control = payload.get("accessControl")
    if access_control is not None and not isinstance(access_control, dict):
        raise ValueError("访问控制配置格式不正确")
    for key in EXPORT_TABLES:
        rows = payload.get(key, [])
        if not isinstance(rows, list):
            raise ValueError(f"配置段 {key} 的格式不正确")
        if any(not isinstance(row, dict) for row in rows):
            raise ValueError(f"配置段 {key} 中存在非法记录")
        seen: set[str] = set()
        for row in rows:
            row_id = str(row.get("id") or "").strip()
            if row_id:
                if row_id in seen:
                    raise ValueError(f"配置段 {key} 中存在重复 id：{row_id}")
                seen.add(row_id)


def counts(payload: dict[str, Any]) -> dict[str, int]:
    return {key: len(payload.get(key, [])) for key in EXPORT_TABLES}


def apply(conn: Connection, payload: dict[str, Any]) -> None:
    validate(payload)
    for key in reversed(list(EXPORT_TABLES)):
        conn.execute(delete(EXPORT_TABLES[key]))
    for key, table in EXPORT_TABLES.items():
        dbops.insert_many_raw(conn, table, payload.get(key, []), apply_defaults=False)

    access_control = payload.get("accessControl") or {}
    for kind in ("http", "stream"):
        item = access_control.get(kind) or {}
        if not isinstance(item, dict):
            raise ValueError("访问控制配置格式不正确")
        deny_service.set_access(
            conn,
            kind,
            int(item.get("mode") or 0),
            str(item.get("denyId") or ""),
            str(item.get("allowId") or ""),
        )


def parse(raw: bytes | str) -> dict[str, Any]:
    text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw
    try:
        payload = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("不是有效的 JSON 文件") from exc
    validate(payload)
    return payload
