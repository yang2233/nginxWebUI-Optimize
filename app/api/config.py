"""基础参数 / HTTP 参数 / Stream 参数接口。"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Form, Request

from ..services import config as config_service
from .deps import db_of, require_admin
from .response import err, ok

router = APIRouter()

_KINDS = {"Basic": "basic", "Http": "http", "Stream": "stream"}


def _list(request: Request, kind: str):  # noqa: ANN202
    with db_of(request).connect() as conn:
        return ok(config_service.list_rows(conn, kind))


@router.post("/api/basic/getBasic")
def get_basic(request: Request, _admin: dict = Depends(require_admin)):
    return _list(request, "basic")


@router.post("/api/basic/getHttp")
def get_http(request: Request, _admin: dict = Depends(require_admin)):
    return _list(request, "http")


@router.post("/api/basic/getStream")
def get_stream(request: Request, _admin: dict = Depends(require_admin)):
    return _list(request, "stream")


def _save(request: Request, kind: str, data: dict):  # noqa: ANN202
    try:
        with db_of(request).connect() as conn:
            row = config_service.save(conn, kind, data)
    except config_service.EmptyContent as exc:
        return err(str(exc))
    return ok(row)


@router.post("/api/basic/insertOrUpdateBasic")
async def save_basic(request: Request, _admin: dict = Depends(require_admin)):
    return _save(request, "basic", dict(await request.form()))


@router.post("/api/basic/insertOrUpdateHttp")
async def save_http(request: Request, _admin: dict = Depends(require_admin)):
    return _save(request, "http", dict(await request.form()))


@router.post("/api/basic/insertOrUpdateStream")
async def save_stream(request: Request, _admin: dict = Depends(require_admin)):
    return _save(request, "stream", dict(await request.form()))


@router.post("/api/basic/applyPreset")
async def apply_preset(
    request: Request,
    kind: str = Form(""),
    rows: str = Form(""),
    _admin: dict = Depends(require_admin),
):
    """应用建议配置：按指令名合并，同名多值指令（如 add_header）追加。"""
    if kind not in {"basic", "http", "stream"}:
        return err("不支持的参数类型")
    try:
        parsed = json.loads(rows or "[]")
    except json.JSONDecodeError:
        return err("建议配置格式不正确")
    if not isinstance(parsed, list):
        return err("建议配置格式不正确")

    try:
        with db_of(request).connect() as conn:
            result = config_service.apply_rows(conn, kind, parsed)
    except (ValueError, KeyError) as exc:
        return err(str(exc) or "应用建议配置失败")
    return ok(result)


@router.post("/api/basic/preview")
def preview_global(
    request: Request,
    kind: str = Form(""),
    _admin: dict = Depends(require_admin),
):
    """预览当前已启用的基础 / HTTP / Stream 参数生成的 nginx 配置片段。"""
    if kind not in config_service.TABLES:
        return err("不支持的参数类型")
    with db_of(request).connect() as conn:
        conf = config_service.preview_global(conn, kind)
    return ok({"kind": kind, "conf": conf})


@router.post("/api/basic/reorder")
def reorder(
    request: Request,
    kind: str = Form(""),
    ids: str = Form(""),
    _admin: dict = Depends(require_admin),
):
    if kind not in config_service.TABLES:
        return err("不支持的参数类型")
    id_list = [item.strip() for item in ids.split(",") if item.strip()]
    if not id_list:
        return err("排序列表为空")
    with db_of(request).connect() as conn:
        config_service.reorder(conn, kind, id_list)
    return ok()


@router.post("/api/basic/delBasic")
def del_basic(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        config_service.delete(conn, "basic", id)
    return ok()


@router.post("/api/basic/delHttp")
def del_http(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        config_service.delete(conn, "http", id)
    return ok()


@router.post("/api/basic/delStream")
def del_stream(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        config_service.delete(conn, "stream", id)
    return ok()
