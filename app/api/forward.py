"""正向代理接口：``/api/forward/*`` 与 ``/adminPage/forward/*``。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request

from ..jsonutil import loads
from ..services import forward as forward_service
from .deps import db_of, require_admin
from .response import err, ok

router = APIRouter()


@router.post("/api/forward/getList")
def get_list(request: Request, _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        return ok(forward_service.list_all(conn))


@router.post("/api/forward/getPage")
def get_page(
    request: Request,
    current: int = Form(1),
    limit: int = Form(10),
    keywords: str = Form(""),
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        return ok(forward_service.page(conn, current, limit, keywords))


@router.post("/api/forward/insertOrUpdate")
@router.post("/adminPage/forward/addOver")
async def save(request: Request, _admin: dict = Depends(require_admin)):
    data = dict(await request.form())
    with db_of(request).connect() as conn:
        try:
            forward_service.save(conn, data)
        except forward_service.ForwardError as exc:
            return err(str(exc))
    return ok()


@router.post("/adminPage/forward/detail")
def detail(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        row = forward_service.detail(conn, id)
    return ok(row) if row is not None else err()


@router.post("/api/forward/del")
@router.post("/adminPage/forward/del")
def delete(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        forward_service.delete(conn, id)
    return ok()


@router.post("/adminPage/forward/setEnable")
def set_enable(
    request: Request,
    id: str = Form(""),
    enable: str = Form("true"),
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        forward_service.set_enable(conn, id, enable)
    return ok()


@router.post("/adminPage/forward/testPort")
def test_port(request: Request, _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        try:
            result = forward_service.test_ports(conn)
        except RuntimeError as exc:
            return err(str(exc))
    return ok(result)


@router.post("/adminPage/forward/preview")
def preview(
    request: Request,
    forward_json: str = Form("", alias="forwardJson"),
    _admin: dict = Depends(require_admin),
):
    """编辑弹窗 / 列表预览：不保存、不写文件。"""
    data = loads(forward_json, {})
    if not isinstance(data, dict):
        return err("参数格式不正确")

    with db_of(request).connect() as conn:
        try:
            return ok(forward_service.preview(conn, data))
        except forward_service.ForwardError as exc:
            return err(str(exc))
