"""单管理员模式：系统只保留 ``admin`` 一个超级管理员，仅支持修改自己的密码。"""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..bootstrap import encode_pass
from ..repo import Repo

MSG_OLD_PASS = "原密码不正确"
MSG_WEAK_PASS = "新密码至少 8 位，且包含大小写字母和数字"
MSG_ADMIN_MISSING = "管理员不存在"


class AdminError(Exception):
    pass


def _strong_password(value: str) -> bool:
    return (
        len(value) >= 8
        and any(char.isupper() for char in value)
        and any(char.islower() for char in value)
        and any(char.isdigit() for char in value)
    )


def change_own_password(conn: Connection, id_: str, old_password: str, new_password: str) -> None:
    """当前登录的 admin 修改自己的密码：必须验证旧密码，新密码有强度要求。"""
    row = Repo(conn).by_id(T.admin, id_)
    if row is None or str(row.get("name") or "") != "admin":
        raise AdminError(MSG_ADMIN_MISSING)
    if row.get("pass") != encode_pass(old_password):
        raise AdminError(MSG_OLD_PASS)
    if not _strong_password(new_password):
        raise AdminError(MSG_WEAK_PASS)
    dbops.update_row(conn, T.admin, id_, {"pass": encode_pass(new_password)})


def ensure_only_admin(conn: Connection) -> int:
    """删除历史遗留的其它管理员，只保留 ``admin``。

    只有 admin 已存在时才清理；admin 不存在时保留其它账号，避免误删后彻底无法登录，
    由首次启动流程创建 admin。
    """
    admin_row = conn.execute(select(T.admin.c.id).where(T.admin.c.name == "admin")).first()
    if admin_row is None:
        return 0

    admin_id = str(admin_row[0])
    stale_ids = [
        str(row[0])
        for row in conn.execute(select(T.admin.c.id).where(T.admin.c.name != "admin"))
    ]
    if not stale_ids:
        return 0

    conn.execute(delete(T.admin_group).where(T.admin_group.c.admin_id.in_(stale_ids)))
    conn.execute(delete(T.credit).where(T.credit.c.admin_id.in_(stale_ids)))
    result = conn.execute(delete(T.admin).where(T.admin.c.id.in_(stale_ids)))
    # 保留 admin 的组关系；历史上没有组管理界面，通常为空
    conn.execute(delete(T.admin_group).where(T.admin_group.c.admin_id != admin_id))
    return int(result.rowcount or 0)
