"""反向代理接口：``/api/server/*`` 与 ``/adminPage/server/*``。"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from .. import dbops
from .. import tables as T
from ..ids import next_id
from ..jsonutil import loads
from ..repo import Repo
from ..serialize import row_to_json
from ..services import cert as cert_service
from ..services import server as server_service
from .deps import db_of, require_admin
from .response import err, ok

router = APIRouter()


@router.post("/api/server/getPage")
def get_page(
    request: Request,
    current: int = Form(1),
    limit: int = Form(10),
    keywords: str = Form(""),
    enable: str = Form("all"),
    proxyType: str = Form("", alias="proxyType"),  # noqa: N803
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        return ok(server_service.page(conn, current, limit, keywords, enable, proxyType))


@router.post("/adminPage/server/detail")
def detail(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        result = server_service.detail(conn, id)
    return ok(result) if result is not None else err()


@router.post("/adminPage/server/preview")
def preview(
    request: Request,
    server_json: str = Form("", alias="serverJson"),
    server_param_json: str = Form("", alias="serverParamJson"),
    location_json: str = Form("", alias="locationJson"),
    _admin: dict = Depends(require_admin),
):
    """编辑弹窗的实时配置预览：不保存、不写文件。"""
    server = loads(server_json, {})
    if not isinstance(server, dict):
        return err()

    with db_of(request).connect() as conn:
        try:
            result = server_service.preview(
                conn,
                server,
                server_param_json,
                location_json,
                request.app.state.settings,
            )
        except ValueError as exc:
            return err(str(exc))
    return ok(result)


@router.post("/adminPage/server/addOver")
def add_over(
    request: Request,
    server_json: str = Form("", alias="serverJson"),
    server_param_json: str = Form("", alias="serverParamJson"),
    location_json: str = Form("", alias="locationJson"),
    _admin: dict = Depends(require_admin),
):
    server = loads(server_json, {})
    if not isinstance(server, dict):
        return err()

    with db_of(request).connect() as conn:
        try:
            server_service.save(
                conn,
                server,
                server_param_json,
                location_json,
                request.app.state.settings,
            )
        except (server_service.PortConflict, ValueError) as exc:
            return err(str(exc))
    return ok()


@router.post("/adminPage/server/del")
def delete(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        server_service.delete(conn, id)
    return ok()


@router.post("/adminPage/server/setEnable")
def set_enable(
    request: Request,
    id: str = Form(""),
    enable: str = Form("true"),
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        server_service.set_enable(conn, id, enable)
    return ok()


@router.post("/adminPage/server/batchCert")
def batch_cert(
    request: Request,
    ids: str = Form(""),
    certId: str = Form("", alias="certId"),  # noqa: N803
    _admin: dict = Depends(require_admin),
):
    """为选中且已开启 HTTPS 的反向代理批量替换证书引用。"""
    with db_of(request).connect() as conn:
        try:
            result = server_service.batch_set_cert(
                conn, ids, certId, request.app.state.settings
            )
        except ValueError as exc:
            return err(str(exc))
    return ok(result)


@router.post("/adminPage/server/testPort")
def test_port(
    request: Request,
    proxyType: str = Form("", alias="proxyType"),  # noqa: N803
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        proxy_types = {part.strip() for part in proxyType.split(",") if part.strip()}
        try:
            result = server_service.test_ports(conn, proxy_types or None)
        except RuntimeError as exc:
            return err(str(exc))
    return ok(result)


@router.post("/adminPage/server/importServer")
def import_server(
    request: Request,
    nginxPath: str = Form("", alias="nginxPath"),  # noqa: N803
    _admin: dict = Depends(require_admin),
):
    if not nginxPath or not Path(nginxPath).is_file():
        return err("目标文件不存在")
    try:
        with db_of(request).connect() as conn:
            server_service.import_from_file(conn, nginxPath, request.app.state.settings)
    except Exception:  # noqa: BLE001
        return err("导入失败：无法解析配置文件")
    return ok("导入成功")


@router.post("/adminPage/server/importFiles")
async def import_files(
    request: Request,
    files: list[UploadFile] = File(...),
    _admin: dict = Depends(require_admin),
):
    """上传一份或多份 nginx 配置，解析其中的 server 块并追加。"""
    if not files:
        return err("没有选择配置文件")

    texts: list[str] = []
    for file in files:
        raw = await file.read()
        if raw:
            texts.append(raw.decode("utf-8-sig", errors="replace"))
    if not texts:
        return err("没有可读取的配置文件")

    try:
        with db_of(request).connect() as conn:
            result = server_service.import_from_texts(conn, texts, request.app.state.settings)
    except Exception:  # noqa: BLE001
        return err("导入失败：无法解析配置文件")
    if result["count"] <= 0 and not result["skipped"]:
        return err("没有解析到 server 配置")
    return ok({"count": result["count"], "files": len(files), "skipped": result["skipped"]})


# ------------------------------------------------------------------ 证书文件
@router.post("/adminPage/server/certFiles")
def cert_files(request: Request, _admin: dict = Depends(require_admin)):
    """列出证书目录下已上传/生成的证书与私钥文件，供 pem / key 路径选择。"""
    return ok(cert_service.list_cert_files(request.app.state.settings))


@router.post("/adminPage/server/uploadCert")
async def upload_cert(
    request: Request,
    file: UploadFile = File(...),
    _admin: dict = Depends(require_admin),
):
    """上传 pem / key 文件到证书目录，返回可直接填进配置的路径。"""
    try:
        path = cert_service.save_cert_file(
            request.app.state.settings,
            file.filename or "",
            await file.read(),
        )
    except cert_service.CertFileError as exc:
        return err(str(exc))
    return ok(path)


# ------------------------------------------------------------------ 开放 API
@router.post("/api/server/insertOrUpdate")
def api_insert_or_update(
    request: Request,
    id: str = Form(""),
    listen: str = Form(""),
    serverName: str = Form("", alias="serverName"),  # noqa: N803
    _admin: dict = Depends(require_admin),
):
    if not listen:
        return err("listen未填写")

    payload = {"id": id, "listen": listen, "server_name": serverName}
    if not id:
        payload["seq"] = next_id()

    with db_of(request).connect() as conn:
        row_id = dbops.insert_or_update(conn, T.server, payload)
        row = Repo(conn).by_id(T.server, row_id)
    return ok(row_to_json("server", row) if row is not None else None)


@router.post("/api/server/delete")
def api_delete(request: Request, id: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        server_service.delete(conn, id)
    return ok()


@router.post("/api/server/getLocationByServerId")
def api_locations(
    request: Request,
    serverId: str = Form("", alias="serverId"),  # noqa: N803
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        result = server_service.detail(conn, serverId)
    return ok(result["locationList"] if result else [])
