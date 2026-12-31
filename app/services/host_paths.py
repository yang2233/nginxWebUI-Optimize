"""宿主机直连模式：历史容器路径引用迁移。"""

from __future__ import annotations

from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..config import Settings
from ..repo import Repo
from . import host_env


def migrate_container_paths(conn: Connection, settings: Settings) -> int:
    """把证书、静态站点与反向代理配置中的容器数据路径改为宿主机可见路径。

    早期版本在宿主机直连模式下把 ``/app/data/...`` 或 ``/host/...`` 直接写入
    数据库，宿主机 nginx 无法读取。启动时按数据卷挂载源与 ``/host`` 映射统一修正，
    返回发生变化的记录数。
    """
    if not host_env.enabled(settings):
        return 0
    changed = 0
    mappings = (
        (T.cert, ("pem", "key")),
        (T.server, ("pem", "key")),
        (T.www, ("dir",)),
        (T.location, ("root_path",)),
    )
    for table, fields in mappings:
        for row in Repo(conn).all(table):
            updates: dict[str, str] = {}
            for field in fields:
                value = str(row.get(field) or "")
                if not value:
                    continue
                fixed = host_env.app_host_path(value, settings)
                if fixed != value:
                    updates[field] = fixed
            if updates:
                dbops.update_row(conn, table, row["id"], updates)
                changed += 1
    return changed
