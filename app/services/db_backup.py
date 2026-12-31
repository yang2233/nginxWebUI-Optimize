"""整库配置备份：保存导出 JSON、恢复配置表，不直接写 nginx 文件。"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import Integer, cast, delete as sql_delete, func, select
from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from .. import backup_data
from ..jsonutil import dumps, loads
from ..repo import Repo

KEEP = 30


def _comment(value: str | None, default: str) -> str:
    return (str(value or "").strip() or default)[:200]


def _counts(payload: dict) -> dict[str, int]:
    return backup_data.counts(payload)


def create(conn: Connection, descr: str | None = None) -> str:
    payload = backup_data.capture(conn)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    bak_id = dbops.insert_row(
        conn,
        T.db_bak,
        {
            "time": stamp,
            "descr": _comment(descr, "手动备份"),
            "data": dumps(payload),
            "counts": dumps(_counts(payload)),
        },
    )
    trim(conn)
    return bak_id


def page(conn: Connection, curr: int, limit: int) -> dict:
    trim(conn)
    total = conn.execute(select(func.count()).select_from(T.db_bak)).scalar_one()
    rows = conn.execute(
        select(T.db_bak.c.id, T.db_bak.c.time, T.db_bak.c.descr, T.db_bak.c.counts)
        .order_by(T.db_bak.c.time.desc(), cast(T.db_bak.c.id, Integer).desc())
        .limit(limit)
        .offset((curr - 1) * limit)
    ).mappings().all()
    records = []
    for row in rows:
        counts = loads(row.get("counts"), {}) or {}
        records.append(
            {
                "id": row["id"],
                "time": row.get("time") or "",
                "descr": row.get("descr") or "",
                "rowCount": sum(int(value or 0) for value in counts.values()),
            }
        )
    return {"count": total, "curr": curr, "limit": limit, "records": records}


def get_payload(conn: Connection, id_: str) -> dict:
    row = Repo(conn).by_id(T.db_bak, id_)
    if row is None:
        raise FileNotFoundError("数据库备份不存在")
    payload = loads(row.get("data"), None)
    if not isinstance(payload, dict):
        raise ValueError("数据库备份内容为空")
    backup_data.validate(payload)
    return payload


def download(conn: Connection, id_: str) -> str:
    payload = get_payload(conn, id_)
    return json.dumps(payload, ensure_ascii=False, indent=2)


def restore(conn: Connection, id_: str) -> dict:
    payload = get_payload(conn, id_)
    backup_data.apply(conn, payload)
    return {"id": id_}


def import_payload(conn: Connection, raw: bytes | str, descr: str | None = None) -> str:
    payload = backup_data.parse(raw)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    bak_id = dbops.insert_row(
        conn,
        T.db_bak,
        {
            "time": stamp,
            "descr": _comment(descr, "导入备份"),
            "data": dumps(payload),
            "counts": dumps(_counts(payload)),
        },
    )
    trim(conn)
    return bak_id


def delete(conn: Connection, id_: str) -> None:
    ids = [part for part in str(id_).split(",") if part]
    if ids:
        conn.execute(sql_delete(T.db_bak).where(T.db_bak.c.id.in_(ids)))


def delete_all(conn: Connection) -> None:
    conn.execute(sql_delete(T.db_bak))


def trim(conn: Connection, keep: int = KEEP) -> None:
    keep = max(1, int(keep))
    old_ids = list(
        conn.execute(
            select(T.db_bak.c.id)
            .order_by(T.db_bak.c.time.desc(), cast(T.db_bak.c.id, Integer).desc())
            .offset(keep)
        ).scalars()
    )
    if old_ids:
        conn.execute(sql_delete(T.db_bak).where(T.db_bak.c.id.in_(old_ids)))
