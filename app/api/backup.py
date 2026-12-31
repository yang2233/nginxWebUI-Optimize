"""备份恢复接口：线上 nginx 文件备份 + 整库配置备份。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response

from .. import backup_data
from ..services import conf as conf_service
from ..services import db_backup, nginx_backup
from .deps import db_of, require_admin, require_super
from .response import err, ok

router = APIRouter()


@router.post("/adminPage/backup/nginx/getPage")
def nginx_page(
    request: Request,
    curr: int = Form(1),
    limit: int = Form(10),
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        return ok(nginx_backup.page(conn, curr, limit))


@router.post("/adminPage/backup/nginx/create")
def nginx_create(
    request: Request,
    descr: str = Form(""),
    _admin: dict = Depends(require_super),
):
    with conf_service.WRITE_LOCK, db_of(request).connect() as conn:
        bak_id = nginx_backup.create(conn, request.app.state.settings, descr or "手动备份")
    return ok({"id": bak_id}) if bak_id else err("没有可备份的线上 nginx 配置文件")


@router.post("/adminPage/backup/nginx/download")
def nginx_download(
    request: Request,
    id: str = Form(""),
    _admin: dict = Depends(require_admin),
):
    try:
        with db_of(request).connect() as conn:
            body, filename = nginx_backup.download(conn, id)
    except (FileNotFoundError, ValueError) as exc:
        return err(str(exc))
    return Response(
        body,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/adminPage/backup/nginx/replace")
def nginx_restore(
    request: Request,
    id: str = Form(""),
    _admin: dict = Depends(require_super),
):
    try:
        with conf_service.WRITE_LOCK, db_of(request).connect() as conn:
            return ok(nginx_backup.restore(conn, request.app.state.settings, id))
    except (FileNotFoundError, ValueError, OSError) as exc:
        return err(str(exc))


@router.post("/adminPage/backup/nginx/del")
def nginx_delete(
    request: Request,
    id: str = Form(""),
    _admin: dict = Depends(require_super),
):
    with conf_service.WRITE_LOCK, db_of(request).connect() as conn:
        nginx_backup.delete(conn, id)
    return ok()


@router.post("/adminPage/backup/nginx/delAll")
def nginx_delete_all(request: Request, _admin: dict = Depends(require_super)):
    with conf_service.WRITE_LOCK, db_of(request).connect() as conn:
        nginx_backup.delete_all(conn)
    return ok()


@router.post("/adminPage/backup/db/getPage")
def db_page(
    request: Request,
    curr: int = Form(1),
    limit: int = Form(10),
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        return ok(db_backup.page(conn, curr, limit))


@router.post("/adminPage/backup/db/create")
def db_create(
    request: Request,
    descr: str = Form(""),
    _admin: dict = Depends(require_super),
):
    with conf_service.WRITE_LOCK, db_of(request).connect() as conn:
        bak_id = db_backup.create(conn, descr or "手动备份")
    return ok({"id": bak_id})


@router.post("/adminPage/backup/db/replace")
def db_restore(
    request: Request,
    id: str = Form(""),
    _admin: dict = Depends(require_super),
):
    try:
        with conf_service.WRITE_LOCK, db_of(request).connect() as conn:
            return ok(db_backup.restore(conn, id))
    except (FileNotFoundError, ValueError) as exc:
        return err(str(exc))


@router.post("/adminPage/backup/db/download")
def db_download(
    request: Request,
    id: str = Form(""),
    _admin: dict = Depends(require_super),
):
    try:
        with db_of(request).connect() as conn:
            body = db_backup.download(conn, id)
    except (FileNotFoundError, ValueError) as exc:
        return err(str(exc))
    return Response(
        body,
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="nginxwebui-db-backup.json"'},
    )


@router.post("/adminPage/backup/db/import")
async def db_import(
    request: Request,
    file: UploadFile = File(...),
    descr: str = Form(""),
    _admin: dict = Depends(require_super),
):
    raw = await file.read()
    if len(raw) > backup_data.MAX_IMPORT_BYTES:
        return err("文件超过 20 MB，拒绝导入")
    try:
        with conf_service.WRITE_LOCK, db_of(request).connect() as conn:
            bak_id = db_backup.import_payload(conn, raw, descr or "导入备份")
    except ValueError as exc:
        return err(str(exc))
    return ok({"id": bak_id})


@router.post("/adminPage/backup/db/del")
def db_delete(
    request: Request,
    id: str = Form(""),
    _admin: dict = Depends(require_super),
):
    with conf_service.WRITE_LOCK, db_of(request).connect() as conn:
        db_backup.delete(conn, id)
    return ok()


@router.post("/adminPage/backup/db/delAll")
def db_delete_all(request: Request, _admin: dict = Depends(require_super)):
    with conf_service.WRITE_LOCK, db_of(request).connect() as conn:
        db_backup.delete_all(conn)
    return ok()
