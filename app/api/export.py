"""运行日志导出。配置数据的导入导出已合并到 /adminPage/backup/db/*。"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse

from .deps import require_admin
from .response import err

router = APIRouter()


@router.get("/adminPage/export/logExport")
@router.post("/adminPage/export/logExport")
def log_export(request: Request, _admin: dict = Depends(require_admin)):
    path: Path = request.app.state.settings.log_dir / "nginxWebUI.log"
    if not path.exists():
        return err("日志文件不存在（还没有产生运行日志）")
    return FileResponse(path, media_type="text/plain; charset=utf-8", filename="nginxWebUI.log")
