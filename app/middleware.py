"""操作记录中间件：在响应结束后落库，不影响业务请求本身。"""

from __future__ import annotations

import json
import logging
import time

from .services import operation as operation_service

logger = logging.getLogger("nginxwebui.operation")

#: 只读取响应体的前 64KB 用于判断 success，避免大响应占内存
_MAX_BODY = 64 * 1024


class OperationLogMiddleware:
    """纯 ASGI 中间件，必须放在 SessionMiddleware 内侧才能拿到登录账号。"""

    def __init__(self, app, db) -> None:  # noqa: ANN001
        self.app = app
        self.db = db

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001
        if scope.get("type") != "http" or scope.get("method") != "POST":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if not operation_service.should_record(path):
            await self.app(scope, receive, send)
            return

        started = time.perf_counter()
        status = 500
        chunks: list[bytes] = []
        captured = 0
        session_before = scope.get("session") or {}
        admin_before = (
            session_before.get("admin")
            if isinstance(session_before, dict) and isinstance(session_before.get("admin"), dict)
            else {}
        )

        async def send_wrapper(message):  # noqa: ANN001
            nonlocal status, captured
            if message["type"] == "http.response.start":
                status = int(message.get("status") or 500)
            elif message["type"] == "http.response.body" and captured < _MAX_BODY:
                body = message.get("body") or b""
                if body:
                    chunks.append(body[: _MAX_BODY - captured])
                    captured += len(body)
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            success = status < 400
            message = ""
            if chunks:
                try:
                    payload = json.loads(b"".join(chunks).decode("utf-8"))
                    if isinstance(payload, dict):
                        if isinstance(payload.get("success"), bool):
                            success = payload["success"]
                        message = str(payload.get("msg") or "")
                except (UnicodeDecodeError, json.JSONDecodeError, TypeError):
                    pass

            session = scope.get("session") or {}
            admin = session.get("admin") if isinstance(session, dict) else None
            admin = admin if isinstance(admin, dict) else admin_before
            client = scope.get("client") or ("", 0)
            try:
                operation_service.record(
                    self.db,
                    admin_id=str(admin.get("id") or ""),
                    admin_name=str(admin.get("name") or ""),
                    ip=str(client[0] or ""),
                    path=path,
                    status=status,
                    success=success,
                    message=message,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                )
            except Exception:  # 记录失败不能影响正常业务
                logger.exception("写操作记录失败: %s", path)
