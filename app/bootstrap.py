"""初始化数据：系统设置、管理员。

规则（重要）：

- 全局参数（基础 / HTTP / Stream）不再默认预填；首次启动后由用户在「全局参数」页
  自行添加，或通过「建议配置」应用推荐项。
- ``--init.admin`` / ``--init.pass`` 只在管理员表为空时创建；已有管理员时直接忽略，
  不会修改密码，更不会动业务数据。
"""

from __future__ import annotations

import hashlib
import logging
import os
from pathlib import Path

from sqlalchemy import func, insert, select, update
from sqlalchemy.engine import Connection

from . import tables as T
from .ids import next_id

logger = logging.getLogger("nginxwebui.bootstrap")

SALT = "nginxWebUI"


def encode_pass(password: str) -> str:
    """Java ``EncodePassUtils``：md5(pass) + md5(固定盐)。"""
    if not password:
        return password
    return hashlib.md5(password.encode("utf-8")).hexdigest() + hashlib.md5(SALT.encode("utf-8")).hexdigest()


def _count(conn: Connection, table) -> int:  # noqa: ANN001
    return conn.execute(select(func.count()).select_from(table)).scalar_one()


def _setting(conn: Connection, key: str) -> str | None:
    row = conn.execute(select(T.setting.c.value).where(T.setting.c.key == key)).first()
    return row[0] if row is not None else None


def ensure_defaults(conn: Connection) -> None:
    """首次运行补齐系统设置；全局参数不预填，由用户配置或应用「建议配置」。"""
    for key in ("denyAllow", "denyAllowStream"):
        if _setting(conn, key) is None:
            conn.execute(insert(T.setting).values(id=next_id(), key=key, value="0"))


#: nginx 路径类设置：仅在数据库尚未配置时由可选环境变量补齐（自动化部署用）
NGINX_ENV_SETTINGS: dict[str, str] = {
    "nginxDir": "NGINXWEBUI_NGINX_DIR",
    "nginxExe": "NGINXWEBUI_NGINX_EXE",
    "nginxPath": "NGINXWEBUI_NGINX_PATH",
}

#: 只配置 NGINXWEBUI_NGINX_DIR 时，按常见布局自动查找 nginx.conf（容器挂载场景）
NGINX_CONF_CANDIDATES = ("nginx.conf", "conf/nginx.conf", "etc/nginx/nginx.conf")

#: 系统 nginx 模块目录的 include（例如 Debian 的 modules-enabled）
NGINX_MODULES_INCLUDE_ENV = "NGINXWEBUI_NGINX_MODULES_INCLUDE"
#: 容器内 nginx worker 用户（Debian 默认配置用 www-data，生成配置需要显式带上）
NGINX_USER_ENV = "NGINXWEBUI_NGINX_USER"


def _ensure_env_basic(conn: Connection, *, name: str, env: str, seq: str) -> None:
    """把环境变量指定的基础参数放到最前面（如系统模块 include、nginx user）。

    只在数据库里还没有同名基础参数时添加；已有配置不覆盖。
    """
    value = os.environ.get(env, "").strip()
    if not value:
        return
    names = {str(row[0] or "").strip().lower() for row in conn.execute(select(T.basic.c.name))}
    if name.lower() in names:
        return
    conn.execute(insert(T.basic).values(id=next_id(), name=name, value=value, seq=seq))
    logger.info("使用环境变量 %s 初始化基础参数 %s=%s", env, name, value)


def _nginx_path_from_env() -> str:
    explicit = os.environ.get("NGINXWEBUI_NGINX_PATH", "").strip()
    if explicit:
        return explicit
    dir_value = os.environ.get("NGINXWEBUI_NGINX_DIR", "").strip()
    if not dir_value:
        return ""
    for relative in NGINX_CONF_CANDIDATES:
        candidate = Path(dir_value) / relative
        if candidate.is_file():
            return str(candidate)
    return ""


def apply_env_settings(conn: Connection) -> None:
    """用环境变量补齐空的 nginx 路径设置和系统模块 include；已有配置不覆盖。"""
    for key, env in NGINX_ENV_SETTINGS.items():
        if key == "nginxPath":
            value = _nginx_path_from_env()
        else:
            value = os.environ.get(env, "").strip()
        if not value:
            continue
        current = _setting(conn, key)
        if current is not None and str(current).strip():
            continue
        if current is None:
            conn.execute(insert(T.setting).values(id=next_id(), key=key, value=value))
        else:
            conn.execute(update(T.setting).where(T.setting.c.key == key).values(value=value))
        source = env if os.environ.get(env, "").strip() else "NGINXWEBUI_NGINX_DIR（自动探测 nginx.conf）"
        logger.info("使用环境变量 %s 初始化 %s=%s", source, key, value)
    # Debian nginx 的 stream 是动态模块，生成 nginx.conf 时需要先 include 模块目录；
    # 生成配置不带 user 时 Debian nginx 会以 nobody 运行 worker，补上 www-data。
    _ensure_env_basic(conn, name="include", env=NGINX_MODULES_INCLUDE_ENV, seq="0")
    _ensure_env_basic(conn, name="user", env=NGINX_USER_ENV, seq="1")


def ensure_admin(conn: Connection, name: str | None, password: str | None) -> str:
    """按 ``--init.admin`` / ``--init.pass`` 初始化唯一的 admin 账号。

    返回 ``created`` / ``exists`` / ``no_args``，调用方据此打印提示。
    """
    if not name or not password:
        return "no_args"
    if str(name).strip() != "admin":
        raise ValueError("系统只支持 admin 一个管理员，--init.admin 必须是 admin")
    if _count(conn, T.admin) > 0 and _admin_exists(conn):
        return "exists"

    conn.execute(
        insert(T.admin).values(
            **{
                "id": next_id(),
                "name": "admin",
                "pass": encode_pass(password),
                "auth": "false",
                "api": "false",
                "type": "0",
            }
        )
    )
    return "created"


def _admin_exists(conn: Connection) -> bool:
    return conn.execute(select(T.admin.c.id).where(T.admin.c.name == "admin")).first() is not None
