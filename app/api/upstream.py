"""负载均衡接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request

from ..jsonutil import loads
from ..services import upstream as upstream_service
from .deps import db_of, require_admin
from .response import err, ok

router = APIRouter()


@router.post("/api/upstream/getPage")
def get_page(
    request: Request,
    current: int = Form(1),
    limit: int = Form(10),
    keywords: str = Form(""),
    proxyType: str = Form("", alias="proxyType"),  # noqa: N803
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        return ok(upstream_service.page(conn, current, limit, keywords, proxyType))


@router.post("/adminPage/upstream/detail")
def detail(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        result = upstream_service.detail(conn, id)
    return ok(result) if result is not None else err()


@router.post("/adminPage/upstream/preview")
def preview(
    request: Request,
    upstream_json: str = Form("", alias="upstreamJson"),
    upstream_server_json: str = Form("", alias="upstreamServerJson"),
    upstream_param_json: str = Form("", alias="upstreamParamJson"),
    _admin: dict = Depends(require_admin),
):
    """编辑弹窗的实时配置预览：不保存、不写文件。"""
    upstream = loads(upstream_json, {})
    if not isinstance(upstream, dict):
        return err()

    with db_of(request).connect() as conn:
        result = upstream_service.preview(
            conn, upstream, upstream_server_json, upstream_param_json
        )
    return ok(result)


@router.post("/adminPage/upstream/addOver")
def add_over(
    request: Request,
    upstream_json: str = Form("", alias="upstreamJson"),
    upstream_server_json: str = Form("", alias="upstreamServerJson"),
    upstream_param_json: str = Form("", alias="upstreamParamJson"),
    _admin: dict = Depends(require_admin),
):
    upstream = loads(upstream_json, {})
    if not isinstance(upstream, dict):
        return err()

    try:
        with db_of(request).connect() as conn:
            upstream_service.save(conn, upstream, upstream_server_json, upstream_param_json)
    except upstream_service.DuplicateName as exc:
        return err(str(exc))
    except ValueError as exc:
        return err(str(exc))
    return ok()


@router.post("/api/upstream/setEnable")
def set_enable(
    request: Request,
    id: str = Form(""),
    enable: bool = Form(True),
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        upstream_service.set_enable(conn, id, enable)
    return ok()


@router.post("/adminPage/upstream/del")
@router.post("/api/upstream/delete")
def delete(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        upstream_service.delete(conn, id)
    return ok()


@router.post("/api/upstream/insertOrUpdate")
def api_insert_or_update(
    request: Request,
    id: str = Form(""),
    name: str = Form(""),
    tactics: str = Form(""),
    proxyType: int = Form(0, alias="proxyType"),  # noqa: N803
    _admin: dict = Depends(require_admin),
):
    if not name:
        return err("name未填写")

    payload = {"id": id, "name": name, "tactics": tactics, "proxy_type": proxyType}
    try:
        with db_of(request).connect() as conn:
            upstream_service.save(conn, payload, "[]", "[]")
    except upstream_service.DuplicateName as exc:
        return err(str(exc))
    return ok()
