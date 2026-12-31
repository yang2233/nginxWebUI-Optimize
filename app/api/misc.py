"""黑白名单 / 密码文件 / 静态站点接口。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import FileResponse

from ..services import deny_allow as deny_service
from ..services import password as password_service
from ..services import www as www_service
from .deps import db_of, require_admin
from .response import err, ok

router = APIRouter()


# ------------------------------------------------------------------ 黑白名单
@router.post("/api/denyAllow/getList")
def deny_list(request: Request, _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        return ok(deny_service.list_all(conn))


@router.post("/api/denyAllow/insertOrUpdate")
@router.post("/adminPage/denyAllow/addOver")
async def deny_save(request: Request, _admin: dict = Depends(require_admin)):
    data = dict(await request.form())
    try:
        with db_of(request).connect() as conn:
            deny_service.save(conn, data)
    except ValueError as exc:
        return err(str(exc))
    return ok()


@router.post("/api/denyAllow/getAccess")
def deny_get_access(request: Request, _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        return ok(deny_service.access(conn))


@router.post("/api/denyAllow/setAccess")
def deny_set_access(
    request: Request,
    kind: str = Form(""),
    mode: int = Form(0),
    deny_id: str = Form("", alias="denyId"),
    allow_id: str = Form("", alias="allowId"),
    _admin: dict = Depends(require_admin),
):
    try:
        with db_of(request).connect() as conn:
            result = deny_service.set_access(conn, kind, mode, deny_id, allow_id)
    except ValueError as exc:
        return err(str(exc))
    return ok(result)


@router.post("/adminPage/denyAllow/detail")
def deny_detail(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        row = deny_service.detail(conn, id)
    return ok(row) if row is not None else err()


@router.post("/api/denyAllow/del")
@router.post("/adminPage/denyAllow/del")
def deny_delete(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    try:
        with db_of(request).connect() as conn:
            deny_service.delete(conn, id)
    except ValueError as exc:
        return err(str(exc))
    return ok()


# ------------------------------------------------------------------ 密码文件
@router.post("/api/password/getList")
def password_list(request: Request, _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        return ok(password_service.list_all(conn))


@router.post("/api/password/insertOrUpdate")
@router.post("/adminPage/password/addOver")
async def password_save(request: Request, _admin: dict = Depends(require_admin)):
    data = dict(await request.form())
    home = request.app.state.settings.home
    try:
        with db_of(request).connect() as conn:
            password_service.save(conn, home, data)
    except password_service.PasswordError as exc:
        return err(str(exc))
    return ok()


@router.post("/adminPage/password/detail")
def password_detail(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        row = password_service.detail(conn, id)
    return ok(row) if row is not None else err()


@router.post("/api/password/del")
@router.post("/adminPage/password/del")
def password_delete(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        password_service.delete(conn, id)
    return ok()


# ------------------------------------------------------------------ 静态站点
@router.post("/api/www/getBases")
def www_bases(request: Request, _admin: dict = Depends(require_admin)):
    """允许的目标目录白名单（服务数据目录/www、nginx html）。"""
    with db_of(request).connect() as conn:
        return ok(www_service.allowed_bases(request.app.state.settings, conn))


@router.post("/api/www/getList")
def www_list(request: Request, _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        return ok(www_service.list_all(conn, request.app.state.settings))


@router.post("/api/www/addOver")
async def www_save(request: Request, _admin: dict = Depends(require_admin)):
    data = dict(await request.form())
    try:
        with db_of(request).connect() as conn:
            www_service.add_over(conn, data, request.app.state.settings)
    except www_service.WwwError as exc:
        return err(str(exc))
    return ok()


@router.post("/api/www/del")
@router.post("/adminPage/www/del")
def www_delete(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    try:
        with db_of(request).connect() as conn:
            www_service.delete(conn, id, request.app.state.settings)
    except www_service.WwwError as exc:
        return err(str(exc))
    return ok()


@router.post("/api/www/detail")
@router.post("/adminPage/www/detail")
def www_detail(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        row = www_service.detail(conn, id)
    return ok(row) if row is not None else err()


@router.post("/api/www/backup")
def www_backup(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    try:
        with db_of(request).connect() as conn:
            return ok(www_service.create_backup(request.app.state.settings, conn, id))
    except www_service.WwwError as exc:
        return err(str(exc))


@router.post("/api/www/getBackups")
def www_backups(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    try:
        with db_of(request).connect() as conn:
            return ok(www_service.list_backups(request.app.state.settings, conn, id))
    except www_service.WwwError as exc:
        return err(str(exc))


@router.post("/api/www/restore")
def www_restore(
    request: Request,
    id: str = Form(""),
    name: str = Form(""),
    _admin: dict = Depends(require_admin),
):
    try:
        with db_of(request).connect() as conn:
            www_service.restore_backup(request.app.state.settings, conn, id, name)
    except www_service.WwwError as exc:
        return err(str(exc))
    return ok()


@router.post("/api/www/backupDel")
def www_backup_delete(
    request: Request,
    id: str = Form(""),
    name: str = Form(""),
    _admin: dict = Depends(require_admin),
):
    try:
        with db_of(request).connect() as conn:
            www_service.delete_backup(request.app.state.settings, conn, id, name)
    except www_service.WwwError as exc:
        return err(str(exc))
    return ok()


@router.post("/api/www/backupDownload")
def www_backup_download(
    request: Request,
    id: str = Form(""),
    name: str = Form(""),
    _admin: dict = Depends(require_admin),
):
    try:
        with db_of(request).connect() as conn:
            path = www_service.backup_path(request.app.state.settings, conn, id, name)
    except www_service.WwwError as exc:
        return err(str(exc))
    return FileResponse(path, media_type="application/zip", filename=path.name)
