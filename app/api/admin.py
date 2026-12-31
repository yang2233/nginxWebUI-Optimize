"""单管理员接口：只保留当前 admin 修改自己的密码。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request

from ..services import admin as admin_service
from .deps import db_of, require_admin
from .response import err, ok

router = APIRouter()


@router.post("/adminPage/admin/changePassword")
def change_password(
    request: Request,
    old_pass: str = Form("", alias="oldPass"),
    new_pass: str = Form("", alias="newPass"),
    admin: dict = Depends(require_admin),
):
    """当前登录的 admin 修改自己的密码，必须验证旧密码。"""
    try:
        with db_of(request).connect() as conn:
            admin_service.change_own_password(conn, str(admin.get("id")), old_pass, new_pass)
    except admin_service.AdminError as exc:
        return err(str(exc))
    return ok()
