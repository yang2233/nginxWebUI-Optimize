"""setting 键值表读写。"""

from __future__ import annotations

from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..ids import next_id
from ..repo import Repo


def get(conn: Connection, key: str) -> str | None:
    row = Repo(conn).first(T.setting, T.setting.c.key == key)
    return row.get("value") if row is not None else None


def set_value(conn: Connection, key: str, value: str | None) -> None:  # noqa: A001
    row = Repo(conn).first(T.setting, T.setting.c.key == key)
    if row is None:
        dbops.insert_row(conn, T.setting, {"key": key, "value": value})
    else:
        dbops.update_row(conn, T.setting, str(row["id"]), {"value": value})


def remove(conn: Connection, key: str) -> None:
    dbops.delete_where(conn, T.setting, T.setting.c.key == key)
