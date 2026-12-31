"""路由公共依赖。"""

from __future__ import annotations

from fastapi import Depends, Request


class NotLoggedIn(Exception):
    """会话不存在时抛出，由 main.py 统一转成 401 JSON。"""


class NoPermission(Exception):
    """已登录但权限不足（非超级管理员），由 main.py 统一转成 403 JSON。"""


def require_admin(request: Request) -> dict:
    admin = request.session.get("admin")
    if admin and request.session.get("isLogin"):
        return admin
    raise NotLoggedIn()


def require_super(admin: dict = Depends(require_admin)) -> dict:
    """超级管理员专用：受限用户（type=1）一律拒绝。"""
    if int(str(admin.get("type") or 0)) != 0:
        raise NoPermission()
    return admin


def db_of(request: Request):  # noqa: ANN201
    return request.app.state.db
