"""证书接口：列表 / 保存 / 删除 / 签发 / 下载 / acme-dns 解析码。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response

from ..services import cert as cert_service
from .deps import db_of, require_admin
from .response import err, ok

router = APIRouter()


@router.post("/api/cert/getPage")
def get_page(
    request: Request,
    current: int = Form(1),
    limit: int = Form(10),
    keywords: str = Form(""),
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        return ok(cert_service.page(conn, current, limit, keywords, request.app.state.settings))


@router.post("/adminPage/cert/detail")
def detail(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        row = cert_service.detail(conn, id, request.app.state.settings)
    return ok(row) if row is not None else err()


async def _save(request: Request):  # noqa: ANN202
    form = await request.form()
    data = {key: str(value) for key, value in form.items() if key not in {"domains", "types", "values"}}

    if not data.get("domain"):
        cert_type = str(data.get("type") or "0")
        if cert_type != "1" or not data.get("pem"):
            return err("域名为空")
    if str(data.get("type") or "0") == "0" and not data.get("dnsType"):
        return err("dns提供商为空")

    with db_of(request).connect() as conn:
        try:
            row = cert_service.save(
                conn,
                request.app.state.settings,
                data,
            )
        except cert_service.CertError as exc:
            return err(str(exc))
    return ok(row)


@router.post("/api/cert/addOver")
async def api_add_over(request: Request, _admin: dict = Depends(require_admin)):
    return await _save(request)


@router.post("/adminPage/cert/addOver")
async def admin_add_over(request: Request, _admin: dict = Depends(require_admin)):
    return await _save(request)


@router.post("/api/cert/del")
@router.post("/adminPage/cert/del")
def delete(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    try:
        with db_of(request).connect() as conn:
            cert_service.delete(conn, request.app.state.settings, id)
    except cert_service.CertError as exc:
        return err(str(exc))
    return ok()


@router.post("/api/cert/apply")
def apply(
    request: Request,
    id: str = Form(""),
    type: str = Form("issue"),  # noqa: A002
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        try:
            success, output = cert_service.apply(conn, request.app.state.settings, id, type)
        except cert_service.CertError as exc:
            return err(str(exc))
    return ok() if success else err(output)


@router.post("/adminPage/cert/parseDomains")
async def parse_domains(
    request: Request,
    path: str = Form(""),
    file: UploadFile | None = File(None),
    _admin: dict = Depends(require_admin),
):
    """从证书文件或本地路径解析适用域名（SAN + CN）。"""
    if file is not None:
        data = await file.read()
        domains = cert_service.domains_from_bytes(data)
    elif path:
        domains = cert_service.domains_from_path(path, request.app.state.settings)
    else:
        return err("请提供证书文件或路径")
    if not domains:
        return err("未能从证书中解析出域名")
    return ok(domains)


@router.post("/adminPage/cert/getTxtValue")
def get_txt_value(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        try:
            codes = cert_service.get_txt_value(conn, request.app.state.settings, id)
        except cert_service.CertError as exc:
            return err(str(exc))
    return ok(codes)


def _download(request: Request, id_: str):  # noqa: ANN202
    with db_of(request).connect() as conn:
        content = cert_service.download_zip(conn, id_, request.app.state.settings)
    if content is None:
        return err("证书文件不存在")

    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="cert.zip"'},
    )


@router.get("/adminPage/cert/download")
def download(request: Request, id: str = "", _admin: dict = Depends(require_admin)):  # noqa: A002
    return _download(request, id)


@router.get("/api/cert/download")
def api_download(request: Request, id: str = "", _admin: dict = Depends(require_admin)):  # noqa: A002
    return _download(request, id)
