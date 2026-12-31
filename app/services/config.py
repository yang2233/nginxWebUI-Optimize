"""基础参数 / HTTP 参数 / Stream 参数，三者结构一致（name + value + seq）。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import update
from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..ids import next_id
from ..jsonutil import to_dict
from ..repo import Repo
from ..serialize import row_to_json

MSG_NO_CONTENT = "参数内容为空"
MSG_BAD_ROWS = "建议配置格式不正确"

#: 这些指令可以在同一上下文出现多次，应用建议配置时按同名追加处理
MULTI_VALUE_PREFIXES = ("add_header", "add_trailer", "proxy_set_header")

TABLES = {
    "basic": T.basic,
    "http": T.http,
    "stream": T.stream,
}


class EmptyContent(Exception):
    pass


def list_rows(conn: Connection, kind: str) -> list[dict]:
    table = TABLES[kind]
    rows = Repo(conn).all(table, order_by="seq")
    return [row_to_json(table.name, row) for row in rows]


def preview_global(conn: Connection, kind: str) -> str:
    """生成某一组全局参数的配置片段（只读，不写库、不落地）。"""
    if kind not in TABLES:
        raise ValueError("不支持的参数类型")
    from ..nginx.builder import ConfBuilder

    return ConfBuilder(Repo(conn)).build_global_preview(kind)


def save(conn: Connection, kind: str, data: dict[str, Any]) -> dict:
    table = TABLES[kind]
    payload = to_dict(data)

    name = payload.get("name")
    value = payload.get("value")
    if not name or not value:
        raise EmptyContent(MSG_NO_CONTENT)

    if not payload.get("id"):
        payload["seq"] = next_id()

    row_id = dbops.insert_or_update(conn, table, payload)
    row = Repo(conn).by_id(table, row_id)
    return row_to_json(table.name, row) if row is not None else {}


def delete(conn: Connection, kind: str, id_: str) -> None:
    dbops.delete_by_id(conn, TABLES[kind], id_)


def apply_rows(conn: Connection, kind: str, rows: list[dict[str, Any]]) -> dict[str, int]:
    """把建议配置合并进现有参数，返回新增 / 更新 / 跳过数量。

    - 同名且同值：跳过
    - 同名单值指令：更新原行的 value（保留 id/seq/启用状态）
    - add_header 等多值指令：追加为新行
    """
    table = TABLES[kind]
    if not isinstance(rows, list):
        raise ValueError(MSG_BAD_ROWS)

    existing = [dict(row) for row in Repo(conn).all(table, order_by="seq")]
    by_name: dict[str, list[dict[str, Any]]] = {}
    for row in existing:
        by_name.setdefault(str(row.get("name") or "").strip(), []).append(row)

    created = updated = skipped = 0
    for item in rows:
        if not isinstance(item, dict):
            raise ValueError(MSG_BAD_ROWS)
        name = str(item.get("name") or "").strip()
        value = str(item.get("value") or "").strip()
        if not name or not value:
            raise ValueError("建议配置中存在空的指令或值")

        candidates = by_name.get(name, [])
        if any(str(row.get("value") or "").strip() == value for row in candidates):
            skipped += 1
            continue

        repeatable = name.startswith(MULTI_VALUE_PREFIXES)
        if candidates and not repeatable:
            row = candidates[0]
            dbops.update_row(conn, table, str(row["id"]), {"value": value})
            row["value"] = value
            updated += 1
            continue

        row_id = dbops.insert_row(
            conn,
            table,
            {"name": name, "value": value, "seq": next_id(), "enable": "true"},
        )
        candidates.append({"id": row_id, "name": name, "value": value})
        by_name[name] = candidates
        created += 1

    return {"created": created, "updated": updated, "skipped": skipped}


def reorder(conn: Connection, kind: str, ids: list[str]) -> None:
    """按传入顺序重写 seq；只更新当前参数表里存在的行。"""
    table = TABLES[kind]
    for index, id_ in enumerate([item for item in ids if item], start=1):
        conn.execute(update(table).where(table.c.id == id_).values(seq=str(index)))
