"""概览接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request

from ..services import monitor as monitor_service
from ..services import settings as settings_service
from .deps import db_of, require_admin, require_super
from .response import ok

router = APIRouter()


@router.post("/adminPage/monitor/load")
def load(_admin: dict = Depends(require_admin)):
    return ok(monitor_service.load_info())


@router.post("/adminPage/monitor/summary")
def summary(request: Request, _admin: dict = Depends(require_admin)):
    cache = getattr(request.app.state, "monitor_cache", None)
    with db_of(request).connect() as conn:
        data = monitor_service.summary(conn, request.app.state.settings, cache)
    return ok(data)


@router.post("/adminPage/monitor/addNginxGiudeOver")
def add_nginx_guide(
    request: Request,
    nginxDir: str = Form("", alias="nginxDir"),  # noqa: N803
    nginxExe: str = Form("", alias="nginxExe"),  # noqa: N803
    _admin: dict = Depends(require_super),
):
    with db_of(request).connect() as conn:
        settings_service.set_value(conn, "nginxDir", nginxDir)
        settings_service.set_value(conn, "nginxExe", nginxExe)
    return ok()
