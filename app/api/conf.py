"""配置上线页：读取 / 校验 / 覆盖 / 重载 / 路径设置 / 进程控制。"""

from __future__ import annotations

import base64
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request

from ..jsonutil import dumps
from ..nginx.builder import ConfBuilder
from ..nginx.importer import parse_params as parse_params_import
from ..nginx.utils import handle_conf
from ..repo import Repo
from ..services import conf as conf_service
from ..services import host_env
from ..services import settings as settings_service
from .deps import db_of, require_admin, require_super
from .response import err, ok

router = APIRouter()


def _settings_of(request: Request):  # noqa: ANN202
    return request.app.state.settings


@router.post("/adminPage/conf/parseParams")
async def parse_params(
    request: Request,
    text: str = Form(""),
    context: str = Form("basic"),
    _admin: dict = Depends(require_admin),
):
    try:
        result = parse_params_import(text, context)
    except ValueError as exc:
        return err(str(exc))
    return ok(result)


def _path_settings(conn) -> dict:  # noqa: ANN001
    return {
        "nginxPath": handle_conf(settings_service.get(conn, "nginxPath")),
        "nginxExe": handle_conf(settings_service.get(conn, "nginxExe")),
        "nginxDir": handle_conf(settings_service.get(conn, "nginxDir")),
    }


def _payload_from_db(conn, settings) -> str:  # noqa: ANN001
    decompose = settings_service.get(conn, "decompose") == "true"
    result = ConfBuilder(Repo(conn)).build_conf(decompose=decompose)
    return dumps(
        {
            "nginxPath": settings_service.get(conn, "nginxPath"),
            "nginxContent": base64.b64encode(result.conf.encode("utf-8")).decode("ascii"),
            "subContent": [base64.b64encode(item.conf.encode("utf-8")).decode("ascii") for item in result.file_list],
            "subName": [item.name for item in result.file_list],
        }
    )


@router.post("/adminPage/conf/nginxStatus")
def nginx_status(request: Request, _admin: dict = Depends(require_admin)):
    running = conf_service.nginx_status(request.app.state.settings)
    return ok("nginx运行状态：" + ("运行中" if running else "未运行"))


@router.post("/adminPage/conf/loadConf")
def load_conf(request: Request, _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        decompose = settings_service.get(conn, "decompose") == "true"
        result = ConfBuilder(Repo(conn)).build_conf(decompose=decompose)
    return ok(
        {
            "conf": result.conf,
            "fileList": [{"name": item.name, "conf": item.conf} for item in result.file_list],
        }
    )


@router.post("/adminPage/conf/loadOrg")
def load_org(
    request: Request,
    nginxPath: str = Form("", alias="nginxPath"),  # noqa: N803
    _admin: dict = Depends(require_admin),
):
    path = host_env.local_path(host_env.normalize_host_path(nginxPath)) if nginxPath else None
    if path is None or not path.is_file():
        if path is not None and path.is_dir():
            return err("目标文件是文件夹，请重新选择")
        return err("目标配置文件不存在")

    conf_d = path.parent / "conf.d"
    files = []
    if conf_d.is_dir():
        for target in sorted(conf_d.glob("*.conf")):
            if target.is_file():
                files.append(
                    {
                        "name": target.name,
                        "conf": target.read_text(encoding="utf-8", errors="replace"),
                    }
                )
    return ok(
        {
            "conf": path.read_text(encoding="utf-8", errors="replace"),
            "fileList": files,
        }
    )


@router.post("/adminPage/conf/getKey")
def get_key(request: Request, key: str = Form(""), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        value = settings_service.get(conn, key)
        if key in {"nginxPath", "nginxExe", "nginxDir"}:
            fixed = handle_conf(host_env.normalize_host_path(value) if request.app.state.settings.host_mode else value)
            if fixed != value:
                settings_service.set_value(conn, key, fixed)
            value = fixed
    return ok(value)


@router.post("/adminPage/conf/saveCmd")
def save_cmd(
    request: Request,
    nginxPath: str = Form("", alias="nginxPath"),  # noqa: N803
    nginxExe: str = Form("", alias="nginxExe"),  # noqa: N803
    nginxDir: str = Form("", alias="nginxDir"),  # noqa: N803
    _admin: dict = Depends(require_super),
):
    with db_of(request).connect() as conn:
        result = conf_service.save_cmd(conn, _settings_of(request), nginxPath, nginxExe, nginxDir)
    return ok({key: value for key, value in result.items() if value is not None})


@router.post("/adminPage/conf/scanDir")
def scan_dir(nginxDir: str = Form("", alias="nginxDir"), _admin: dict = Depends(require_admin)):  # noqa: N803
    if not nginxDir:
        return err("安装目录不能为空")
    return ok(conf_service.scan_dir(nginxDir))


@router.post("/adminPage/conf/check")
def check(
    request: Request,
    nginxPath: str = Form("", alias="nginxPath"),  # noqa: N803
    nginxExe: str = Form("", alias="nginxExe"),  # noqa: N803
    nginxDir: str = Form("", alias="nginxDir"),  # noqa: N803
    payload_json: str = Form("", alias="json"),
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        defaults = _path_settings(conn)
        payload = payload_json or _payload_from_db(conn, _settings_of(request))

    ok_flag, text = conf_service.check_conf(
        _settings_of(request),
        nginxPath or defaults["nginxPath"],
        nginxExe or defaults["nginxExe"],
        nginxDir or defaults["nginxDir"],
        payload,
    )
    return ok(text) if ok_flag else err(text)


@router.post("/adminPage/conf/checkBase")
def check_base(request: Request, _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        defaults = _path_settings(conn)
        payload = _payload_from_db(conn, _settings_of(request))
    ok_flag, text = conf_service.check_conf(
        _settings_of(request),
        defaults["nginxPath"],
        defaults["nginxExe"],
        defaults["nginxDir"],
        payload,
    )
    return ok(text) if ok_flag else err(text)


@router.post("/adminPage/conf/replace")
def replace(
    request: Request,
    payload_json: str = Form("", alias="json"),
    descr: str = Form(""),
    _admin: dict = Depends(require_admin),
):
    with conf_service.WRITE_LOCK, db_of(request).connect() as conn:
        payload = payload_json or _payload_from_db(conn, _settings_of(request))
        try:
            conf_service.replace_conf(conn, _settings_of(request), payload, descr)
        except IsADirectoryError as exc:
            return err(str(exc))
        except ValueError as exc:
            return err(str(exc))
        except Exception as exc:  # noqa: BLE001
            return err("替换失败:" + str(exc))
    return ok("替换成功，原文件已备份")


@router.post("/adminPage/conf/reload")
def reload(
    request: Request,
    nginxPath: str = Form("", alias="nginxPath"),  # noqa: N803
    nginxExe: str = Form("", alias="nginxExe"),  # noqa: N803
    nginxDir: str = Form("", alias="nginxDir"),  # noqa: N803
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        defaults = _path_settings(conn)
    ok_flag, text = conf_service.reload_nginx(
        _settings_of(request),
        nginxExe or defaults["nginxExe"],
        nginxPath or defaults["nginxPath"],
        nginxDir or defaults["nginxDir"],
    )
    return ok(text) if ok_flag else err(text)


@router.post("/adminPage/conf/decompose")
def decompose(request: Request, decompose: str = Form("false"), _admin: dict = Depends(require_admin)):
    with db_of(request).connect() as conn:
        settings_service.set_value(conn, "decompose", decompose)
    return ok()


@router.post("/adminPage/conf/runCmd")
def run_cmd(
    request: Request,
    cmd: str = Form(""),
    _admin: dict = Depends(require_admin),
):
    with db_of(request).connect() as conn:
        exe = settings_service.get(conn, "nginxExe")
        nginx_path = settings_service.get(conn, "nginxPath")
        nginx_dir = settings_service.get(conn, "nginxDir")

    _, text = conf_service.run_nginx_cmd(
        cmd,
        exe=exe,
        nginx_path=nginx_path,
        nginx_dir=nginx_dir,
    )
    return ok(text)


@router.post("/adminPage/conf/getLastCmd")
def get_last_cmd(request: Request, type: str = Form(""), _admin: dict = Depends(require_admin)):  # noqa: A002
    with db_of(request).connect() as conn:
        return ok(settings_service.get(conn, type))
