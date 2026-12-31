"""参数模板接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request

from ..services import template as template_service
from .deps import db_of, require_admin
from .response import err, ok

router = APIRouter()


@router.post("/adminPage/template/getTemplate")
def get_template(request: Request, _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        return ok(template_service.list_all(conn))


@router.post("/adminPage/template/detail")
def detail(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        result = template_service.detail(conn, id)
    return ok(result) if result is not None else err()


@router.post("/adminPage/template/setDefault")
def set_default(
    request: Request,
    id: str = Form(""),
    is_default: str = Form("0", alias="isDefault"),
    _admin: dict = Depends(require_admin),
):
    try:
        with db_of(request).connect() as conn:
            template_service.set_default(conn, id, str(is_default).strip().lower() in {"1", "true"})
    except ValueError as exc:
        return err(str(exc))
    return ok()


@router.post("/adminPage/template/defaults")
def defaults(request: Request, _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        return ok(template_service.defaults(conn))


@router.post("/adminPage/template/addOver")
def add_over(
    request: Request,
    id: str = Form(""),
    name: str = Form(""),
    def_: str = Form("", alias="def"),
    param_json: str = Form("", alias="paramJson"),
    is_default: str = Form("0", alias="isDefault"),
    _admin: dict = Depends(require_admin),
):
    try:
        with db_of(request).connect() as conn:
            template_service.save(
                conn,
                {"id": id, "name": name, "def": def_, "is_default": is_default},
                param_json,
            )
    except template_service.DuplicateName as exc:
        return err(str(exc))
    return ok()


@router.post("/adminPage/template/del")
def delete(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        template_service.delete(conn, id)
    return ok()
