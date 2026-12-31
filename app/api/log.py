"""日志文件登记 / 实时读取 / 下载。"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import FileResponse, StreamingResponse

from ..services import logs as log_service
from ..services import host_env
from .deps import db_of, require_admin
from .response import err, ok

router = APIRouter()


@router.post("/adminPage/log/files")
def files(request: Request, _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        return ok(log_service.list_files(conn))


@router.post("/adminPage/log/setDir")
def set_dir(
    request: Request,
    dir: str = Form(""),
    _admin: dict = Depends(require_admin),
):
    """设置自定义日志目录；dir 留空则恢复自动解析（nginxDir/logs）。"""
    with db_of(request).connect() as conn:
        try:
            log_service.set_logs_dir(conn, dir)
        except log_service.LogError as exc:
            return err(str(exc))
        return ok(log_service.list_files(conn))


@router.post("/adminPage/log/tailPath")
def tail_path(
    request: Request,
    path: str = Form(""),
    guid: str = Form(""),
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        target = log_service.resolve_file(conn, path)
    if target is None:
        return err("日志文件不存在")
    return ok(log_service.tail_state(guid or path, target))


@router.get("/adminPage/log/streamPath")
async def stream_path(
    request: Request,
    path: str = "",
    guid: str = "",
    _admin: dict = Depends(require_admin),
):
    """实时日志 SSE：页面用 EventSource 订阅，服务端按 0.8s 推送增量（替代前端每秒轮询）。"""
    with db_of(request).connect() as conn:
        target = log_service.resolve_file(conn, path)
    if target is None:
        return err("日志文件不存在")

    async def event_stream():
        key = guid or path
        try:
            while not await request.is_disconnected():
                data = log_service.tail_state(key, target)
                yield "data: " + json.dumps(data, ensure_ascii=False) + "\n\n"
                await asyncio.sleep(0.8)
        except asyncio.CancelledError:
            return

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.post("/adminPage/log/history")
def history(
    request: Request,
    path: str = Form(""),
    keyword: str = Form(""),
    limit: int = Form(200),
    offset: int = Form(0),
    status: str = Form(""),
    method: str = Form(""),
    use_regex: int = Form(0, alias="useRegex"),
    since: int = Form(0),
    until: int = Form(0),
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        try:
            return ok(
                log_service.history(
                    conn,
                    path,
                    keyword,
                    limit,
                    offset=offset,
                    status=status,
                    method=method,
                    use_regex=use_regex,
                    since=since,
                    until=until,
                )
            )
        except log_service.LogError as exc:
            return err(str(exc))


@router.get("/adminPage/log/downPath")
def download_path(request: Request, path: str = "", _admin: dict = Depends(require_admin)):  # noqa: A002
    with db_of(request).connect() as conn:
        target = log_service.resolve_file(conn, path)
    if target is None:
        return err("日志文件不存在")
    return FileResponse(target, media_type="application/octet-stream", filename=target.name)


@router.post("/adminPage/log/getPage")
def get_page(
    request: Request,
    curr: int = Form(1),
    limit: int = Form(10),
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        return ok(log_service.page(conn, curr, limit))


@router.post("/adminPage/log/addOver")
async def add_over(request: Request, _admin: dict = Depends(require_admin)):
    data = dict(await request.form())
    try:
        with db_of(request).connect() as conn:
            log_service.save(conn, data)
    except log_service.LogError as exc:
        return err(str(exc))
    return ok()


@router.post("/adminPage/log/detail")
def detail(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        row = log_service.detail(conn, id)
    return ok(row) if row is not None else err()


@router.post("/adminPage/log/del")
def delete(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        log_service.delete(conn, id)
    return ok()


@router.post("/adminPage/log/tailCmd")
def tail(
    request: Request,
    id: str = Form(""),
    guid: str = Form(""),
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        row = log_service.detail(conn, id)
    if row is None or not row.get("path"):
        return ok("")
    path = str(row["path"])
    if host_env.enabled():
        path = host_env.local_path(host_env.normalize_host_path(path) or path)
    return ok(log_service.tail(guid or id, path))


@router.get("/adminPage/log/down")
def download(request: Request, id: str = "", _admin: dict = Depends(require_admin)):  # noqa: A002
    with db_of(request).connect() as conn:
        row = log_service.detail(conn, id)
    if row is None or not row.get("path"):
        return err("路径非文件")

    raw_path = str(row["path"])
    if host_env.enabled():
        raw_path = host_env.normalize_host_path(raw_path) or raw_path
    path = host_env.local_path(raw_path)
    if not path.is_file():
        return err("路径非文件")
    return FileResponse(path, media_type="application/octet-stream", filename=path.name)
