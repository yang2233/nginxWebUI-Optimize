"""统一响应包，对齐 Java ``JsonResult``。

- 成功：``{"success": true, "status": "200", "obj": ...}``（obj 可省略）
- 失败：``{"success": false, "status": "500", "msg": "..."}``（msg 可省略）
- 未登录：``status = "401"``
"""

from __future__ import annotations

from fastapi.responses import JSONResponse

_UNSET = object()


def ok(obj=_UNSET) -> JSONResponse:  # noqa: ANN001
    body: dict = {"success": True, "status": "200"}
    if obj is not _UNSET:
        body["obj"] = obj
    return JSONResponse(body)


def err(msg: str | None = None, status: str = "500") -> JSONResponse:
    body: dict = {"success": False, "status": status}
    if msg:
        body["msg"] = msg
    return JSONResponse(body)
