"""密码文件（htpasswd）服务，移植 ``PasswordController``。

写入格式与 Java 版一致：
- Windows：明文 ``user:pass``
- Linux：Unix crypt（优先 crypt 模块，缺失时退回 nginx 支持的 ``{SHA}``）
"""

from __future__ import annotations

import base64
import hashlib
import platform
import re
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..jsonutil import to_dict
from ..repo import Repo
from ..serialize import row_to_json

MSG_NAME_REPEAT = "用户名重复"
MSG_FILE_ERROR = "目标文件是文件夹，请重新选择"

_UNSAFE = re.compile(r"[\s?<>|\"#&;'`]")


class PasswordError(Exception):
    pass


def list_all(conn: Connection) -> list[dict]:
    return [row_to_json("password", row) for row in Repo(conn).all(T.password)]


def detail(conn: Connection, id_: str) -> dict | None:
    row = Repo(conn).by_id(T.password, id_)
    return row_to_json("password", row) if row is not None else None


def _count_by_name(conn: Connection, name: str, exclude_id: str | None = None) -> int:
    clause = T.password.c.name == name
    if exclude_id:
        clause = clause & (T.password.c.id != exclude_id)
    return conn.execute(select(func.count()).select_from(T.password).where(clause)).scalar_one()


def _hash_line(username: str, password: str) -> str:
    if platform.system() == "Windows":
        return f"{username}:{password}"

    try:
        import crypt  # type: ignore[import-not-found]

        return f"{username}:{crypt.crypt(password, crypt.mksalt(crypt.METHOD_MD5))}"
    except Exception:
        digest = hashlib.sha1(password.encode("utf-8")).digest()
        return f"{username}:{{SHA}}" + base64.b64encode(digest).decode("ascii")


def save(conn: Connection, home: Path, password: dict) -> str:
    data = to_dict(password)
    name = str(data.get("name") or "")

    if not name or ".." in name or "/" in name or "\\" in name:
        raise PasswordError(MSG_FILE_ERROR)
    name = _UNSAFE.sub("", name)
    data["name"] = name

    is_new = not data.get("id")
    if _count_by_name(conn, name, None if is_new else str(data.get("id"))) > 0:
        raise PasswordError(MSG_NAME_REPEAT)

    target = home / "password" / name
    target.parent.mkdir(parents=True, exist_ok=True)

    if not is_new:
        old = Repo(conn).by_id(T.password, str(data["id"]))
        if old is not None and old.get("path"):
            Path(str(old["path"])).unlink(missing_ok=True)

    data["path"] = str(target).replace("\\", "/")
    target.write_text(_hash_line(name, str(data.get("pass") or "")), encoding="utf-8")

    return dbops.insert_or_update(conn, T.password, data)


def delete(conn: Connection, id_: str) -> None:
    for single in str(id_).split(","):
        if not single:
            continue
        row = Repo(conn).by_id(T.password, single)
        dbops.delete_where(conn, T.password, T.password.c.id == single)
        if row is not None and row.get("path"):
            Path(str(row["path"])).unlink(missing_ok=True)
