"""操作记录接口（仅超级管理员）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request

from ..services import operation as operation_service
from .deps import db_of, require_super
from .response import ok

router = APIRouter()


@router.post("/adminPage/operation/getPage")
def get_page(
    request: Request,
    curr: int = Form(1),
    limit: int = Form(10),
    keywords: str = Form(""),
    _admin: dict = Depends(require_super),
):
    with db_of(request).connect() as conn:
        return ok(operation_service.page(conn, curr, limit, keywords))
