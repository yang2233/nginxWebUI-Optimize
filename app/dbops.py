"""写入语义，对齐 Java ``SqlHelper``：

- ``insert``：**总是**分配新 id（客户端带来的 id 会被丢弃）
- ``insert_or_update``：id 存在则按「只更新非空字段」执行，否则插入
- 插入时补 ``@InitValue`` 默认值，并写入 create_time / update_time
"""

from __future__ import annotations

import time
from typing import Any, Iterable

from sqlalchemy import delete, insert, select, update
from sqlalchemy.engine import Connection

from . import tables as T
from .ids import next_id


def now_ms() -> int:
    return int(time.time() * 1000)


def _columns(table, data: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in data.items() if key in table.c}


def insert_row(conn: Connection, table, data: dict[str, Any]) -> str:
    row = _columns(table, data)
    row["id"] = next_id()
    stamp = now_ms()
    row["create_time"] = stamp
    row["update_time"] = stamp

    for key, default in T.DEFAULTS.get(table.name, {}).items():
        if row.get(key) is None:
            row[key] = default

    conn.execute(insert(table).values(**row))
    return row["id"]


def update_row(conn: Connection, table, id_: str, data: dict[str, Any]) -> None:
    values = {
        key: value
        for key, value in _columns(table, data).items()
        if key != "id" and value is not None
    }
    values["update_time"] = now_ms()
    conn.execute(update(table).where(table.c.id == id_).values(**values))


def insert_or_update(conn: Connection, table, data: dict[str, Any]) -> str:
    id_ = data.get("id")
    if id_ and conn.execute(select(table.c.id).where(table.c.id == id_)).first() is not None:
        update_row(conn, table, id_, data)
        return str(id_)
    return insert_row(conn, table, data)


def delete_by_id(conn: Connection, table, id_: str) -> None:
    for single in str(id_).split(","):
        if single:
            conn.execute(delete(table).where(table.c.id == single))


def delete_where(conn: Connection, table, clause) -> None:  # noqa: ANN001
    conn.execute(delete(table).where(clause))


def insert_many(conn: Connection, table, rows: Iterable[dict[str, Any]]) -> None:
    for row in rows:
        insert_row(conn, table, row)


def insert_raw(conn: Connection, table, data: dict[str, Any]) -> str:
    """保留 id 的插入（用于跨节点配置同步，不能打断 server_id 之类的引用）。"""
    row = _prepare_raw_row(table, data)
    conn.execute(insert(table).values(**row))
    return str(row["id"])


def _prepare_raw_row(table, data: dict[str, Any], *, apply_defaults: bool = True) -> dict[str, Any]:
    row = _columns(table, data)
    row.setdefault("id", next_id())
    stamp = now_ms()
    row.setdefault("create_time", stamp)
    row.setdefault("update_time", stamp)

    if apply_defaults:
        for key, default in T.DEFAULTS.get(table.name, {}).items():
            if row.get(key) is None:
                row[key] = default
    return row


def insert_many_raw(
    conn: Connection,
    table,
    rows: Iterable[dict[str, Any]],
    *,
    batch_size: int = 500,
    apply_defaults: bool = True,
) -> int:
    """批量保留 id 的插入，用于快照回滚等大表恢复。

    每批使用 executemany，避免一万多条参数逐条走网络往返。
    所有行补齐为目标表的完整列集合，保证每批键一致。
    """
    columns = [column.name for column in table.columns]
    batch: list[dict[str, Any]] = []
    total = 0
    for data in rows:
        row = _prepare_raw_row(table, data, apply_defaults=apply_defaults)
        batch.append({name: row.get(name) for name in columns})
        if len(batch) >= batch_size:
            conn.execute(insert(table), batch)
            total += len(batch)
            batch.clear()
    if batch:
        conn.execute(insert(table), batch)
        total += len(batch)
    return total
