"""文件上传（静态站点 zip、证书文件）。"""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Request, UploadFile

from .deps import require_admin
from .response import err, ok

router = APIRouter()


@router.post("/adminPage/main/upload")
async def upload(
    request: Request,
    file: UploadFile = File(...),
    _admin: dict = Depends(require_admin),
):
    name = Path((file.filename or "upload.zip").replace("\\", "/")).name or "upload.zip"
    if name in {".", ".."}:
        name = "upload.zip"
    # 上传临时文件统一放在数据目录 temp 下，避免落到进程当前目录污染项目根
    root = Path(request.app.state.settings.temp_dir) / "uploads"
    root.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="nginxwebui-upload-", dir=str(root)))
    target = directory / name
    try:
        target.write_bytes(await file.read())
    except OSError:
        return err()
    return ok(str(target).replace("\\", "/"))
