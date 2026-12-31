"""配置文件与 nginx 控制，移植 ``ConfController`` / ``ConfService.replace``。

与 Java 版的差异：
- 命令执行改为 argv 列表（无 shell），并校验 nginxExe 的文件名白名单；
- 写 conf.d 时**不再整目录删除**，只覆盖/清理本系统管理的文件；
- 失败时返回 ``success=false``（Java 的 check 失败也返回成功，前端只能靠输出文本判断）。
"""

from __future__ import annotations

import base64
import json
import os
import platform
import re
import shutil
import threading
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..config import Settings
from ..jsonutil import loads
from ..nginx.utils import handle_conf, handle_path
from . import exec as exec_service
from . import cert as cert_service
from . import host_env
from . import host_nginx
from . import settings as settings_service

RESOURCES = Path(__file__).resolve().parent.parent / "resources"

MSG_VERIFY_OK = "校验成功"
MSG_VERIFY_FAIL = "校验失败"
MSG_RELOAD_OK = "重新装载成功"
MSG_RELOAD_FAIL = "重新装载失败"
MSG_RUN_OK = "运行成功"
MSG_RUN_FAIL = "运行失败"
MSG_REPLACE_OK = "替换成功，原文件已备份"
MSG_ERROR_FOLDER = "目标文件是文件夹，请重新选择"
MSG_NOT_EXIST = "目标配置文件不存在"
MSG_NOT_ALLOWED = "不被允许的命令"
MSG_PATH_NOTICE = "conf文件路径未配置"

SAFE_EXE_NAMES = {"nginx", "nginx.exe", "openresty", "openrestys.exe"}

#: 上线、回滚线上文件、恢复数据库之间的共享锁；避免多个操作同时改配置。
WRITE_LOCK = threading.RLock()


# ---------------------------------------------------------------- 资源与路径
def ensure_nginx_files(settings: Settings, nginx_path: str | None = None) -> None:
    """首次启动补齐本地兜底 nginx 文件；已配置外部 nginx 时不再往 data 解压。"""
    if nginx_path:
        try:
            if Path(nginx_path).resolve() != (settings.home / "nginx.conf").resolve():
                return
        except OSError:
            pass

    conf = settings.home / "nginx.conf"
    if not conf.exists() and (RESOURCES / "nginx.conf").is_file():
        shutil.copyfile(RESOURCES / "nginx.conf", conf)

    if not (settings.home / "fastcgi.conf").exists() and (RESOURCES / "conf.zip").is_file():
        with zipfile.ZipFile(RESOURCES / "conf.zip") as archive:
            archive.extractall(settings.home)


def sanitize_exe(value: str | None) -> str | None:
    """只允许 nginx / openresty 的可执行文件名，挡住请求里塞任意命令。"""
    if not value:
        return None
    value = value.strip().strip('"')
    if not value or any(char in value for char in "\r\n;|&"):
        return None
    if Path(value).name.lower() not in SAFE_EXE_NAMES:
        return None
    return value


def resolve_nginx_dir(settings: Settings, nginx_exe: str | None, nginx_dir: str | None) -> str:
    if nginx_dir:
        return nginx_dir

    exe = (nginx_exe or "").replace('"', "").strip()
    if exe:
        index = max(exe.rfind("/"), exe.rfind("\\"))
        if index > 0:
            return exe[:index]

    fallback = settings.home / "nginx-prefix"
    (fallback / "logs").mkdir(parents=True, exist_ok=True)
    (fallback / "temp").mkdir(parents=True, exist_ok=True)
    return str(fallback)


def ensure_prefix_dirs(prefix: str | None) -> None:
    """nginx 不会自动创建 logs/temp，校验/启动前补齐，避免 CreateFile 失败。"""
    if not prefix:
        return
    root = host_env.local_path(prefix)
    for name in ("logs", "temp"):
        try:
            (root / name).mkdir(parents=True, exist_ok=True)
        except OSError:
            # 目录不可写时让 nginx 自己报错，保留原始错误信息
            pass


def clean_empty_pid(prefix: str | None) -> None:
    if not prefix:
        return
    pid = host_env.local_path(prefix) / "logs" / "nginx.pid"
    try:
        if pid.is_file() and pid.stat().st_size == 0:
            pid.unlink()
    except OSError:
        pass


def append_path_hint(output: str, nginx_exe: str | None, nginx_dir: str | None) -> str:
    if not output:
        return output
    if "No mapping for the Unicode character" in output:
        return (
            output
            + "\n【路径提示】Windows 版 nginx 不支持含中文/非 ASCII 的路径。"
            "请把 nginx 放到纯英文目录（例如 D:\\nginx），"
            "或用 mklink /J 建一个英文目录联接。"
        )
    if "invalid PID number" in output or "nginx.pid" in output:
        return output + "\n【提示】nginx 当前没有在运行（pid 文件为空或失效），请先启动 nginx 再执行重载。"
    if "could not open error log file" in output:
        return (
            output
            + "\n【路径提示】prefix 是「安装目录」，该目录下需要有 logs/ 和 temp/；"
            "未填安装目录时会退回到可执行文件所在目录。"
        )
    return output


# ---------------------------------------------------------------- 写入/校验
def _decode(value: str | None) -> str:
    if not value:
        return ""
    return base64.b64decode(value).decode("utf-8")


def parse_payload(payload: str, default_nginx_path: str | None = None) -> dict[str, Any]:
    data = loads(payload, {}) or {}
    nginx_path = data.get("nginxPath") or default_nginx_path

    sub_content = [_decode(item) for item in (data.get("subContent") or [])]
    sub_name = list(data.get("subName") or [])
    return {
        "nginxPath": nginx_path,
        "nginxContent": _decode(data.get("nginxContent")),
        "subContent": sub_content,
        "subName": sub_name,
    }


#: 记录本系统生成过、可以安全清理的 conf.d 文件
_MANAGED_FILE = ".nginxwebui-managed.json"
_INCLUDE_RE = re.compile(r"include\s+conf\.d/([^;\s]+)\s*;")


def _included_conf_files(path: Path) -> set[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    return {name for name in _INCLUDE_RE.findall(text) if name and "*" not in name}


def _stage_text(path: Path, content: str) -> Path:
    """把内容写到同目录临时文件，全部写成功后再原子替换。"""
    temp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    temp.write_text(content, encoding="utf-8")
    return temp


def write_conf_files(
    settings: Settings,
    nginx_path: str,
    content: str,
    sub_contents: list[str],
    sub_names: list[str],
) -> None:
    path = Path(nginx_path)
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)

    conf_d = parent / "conf.d"
    conf_d.mkdir(parents=True, exist_ok=True)
    manifest = conf_d / _MANAGED_FILE

    previous = _included_conf_files(path) if path.is_file() else set()
    # 旧 server 文件里 include 的黑白名单文件（deny_* / acl.*）也要纳入清理范围
    for old_file in conf_d.glob("*.conf"):
        previous.update(_included_conf_files(old_file))
    if manifest.is_file():
        try:
            saved = json.loads(manifest.read_text(encoding="utf-8"))
            if isinstance(saved, list):
                previous.update(str(item) for item in saved)
        except (OSError, ValueError):
            pass

    current = {str(name) for name in sub_names}
    manifest_text = json.dumps(sorted(current), ensure_ascii=False)

    # 文件和清单都没变时不要重写，避免一次只改数据库配置也触发整批文件落盘
    if path.is_file():
        try:
            unchanged = path.read_text(encoding="utf-8", errors="replace") == content
            if unchanged:
                for name, sub_content in zip(sub_names, sub_contents, strict=False):
                    target = conf_d / name
                    if not target.is_file() or target.read_text(
                        encoding="utf-8", errors="replace"
                    ) != sub_content:
                        unchanged = False
                        break
            if unchanged and previous == current:
                saved_text = manifest.read_text(encoding="utf-8") if manifest.is_file() else None
                if saved_text == manifest_text:
                    return
        except OSError:
            pass

    staged: list[tuple[Path, Path]] = []
    try:
        # 先落全部临时文件，再统一替换；避免写到一半把线上配置截断
        staged.append((_stage_text(path, content), path))
        for name, sub_content in zip(sub_names, sub_contents, strict=False):
            target = conf_d / name
            staged.append((_stage_text(target, sub_content), target))
        staged.append((_stage_text(manifest, manifest_text), manifest))
        for temp, target in staged:
            os.replace(temp, target)
    finally:
        for temp, _target in staged:
            temp.unlink(missing_ok=True)

    for name in previous - current:
        target = conf_d / Path(name).name
        if target.is_file():
            target.unlink()

    if (RESOURCES / "conf.zip").is_file():
        with zipfile.ZipFile(RESOURCES / "conf.zip") as archive:
            archive.extractall(parent)


def run_nginx_test(settings: Settings, nginx_exe: str | None, nginx_dir: str | None, tmp_path: str) -> tuple[bool, str]:
    exe = sanitize_exe(nginx_exe)
    resolved = exec_service.resolve_executable(exe) if exe else None
    if not resolved:
        return False, "未配置 nginx 可执行文件，或该文件不存在。请在「路径设置」里填写 nginx.exe / nginx 的完整路径。"

    dir_ = resolve_nginx_dir(settings, exe, nginx_dir)
    ensure_prefix_dirs(dir_)
    if host_env.enabled(settings):
        args = [resolved, "-t", "-c", host_env.host_path(tmp_path)]
        if dir_:
            args += ["-p", host_env.host_path(dir_)]
    else:
        args = [resolved, "-t", "-c", tmp_path]
        if dir_:
            args += ["-p", dir_]

    code, output = exec_service.run(args, timeout=30)
    output = append_path_hint(output, exe, nginx_dir)
    clean_empty_pid(dir_)
    display = "命令: " + " ".join(args) + "\n" + output
    return code == 0 and "successful" in output.lower(), display


def _cert_preflight(settings: Settings, data: dict[str, Any]) -> list[str]:
    """校验生成配置里引用的 SSL 证书 / 私钥文件，失败时不必再执行 nginx -t。"""
    texts = [data.get("nginxContent") or "", *(data.get("subContent") or [])]
    return cert_service.preflight_config(texts, settings)


def _cert_preflight_message(heading: str, action: str, issues: list[str]) -> str:
    lines = "\n".join(f"- {item}" for item in issues)
    return (
        f"{heading}\nSSL 证书检查未通过，已停止{action}：\n{lines}\n"
        "请在「证书管理」修复证书文件，或在代理编辑中重新选择证书后再试。"
    )


def check_conf(settings: Settings, nginx_path: str | None, nginx_exe: str | None, nginx_dir: str | None, payload: str) -> tuple[bool, str]:
    data = parse_payload(payload, nginx_path) if payload else None
    if data is None:
        return False, MSG_VERIFY_FAIL

    cert_issues = _cert_preflight(settings, data)
    if cert_issues:
        return False, _cert_preflight_message(MSG_VERIFY_FAIL, "校验", cert_issues)

    if host_env.enabled(settings):
        tmp_dir = host_env.local_path(f"/tmp/nginxwebui-check-{uuid4().hex[:12]}")
        tmp_path = tmp_dir / "nginx.conf"
        try:
            write_conf_files(settings, str(tmp_path), data["nginxContent"], data["subContent"], data["subName"])
            ok, display = run_nginx_test(settings, nginx_exe, nginx_dir, str(tmp_path))
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
    else:
        tmp_path = settings.home / "temp" / "nginx.conf"
        write_conf_files(settings, str(tmp_path), data["nginxContent"], data["subContent"], data["subName"])
        ok, display = run_nginx_test(settings, nginx_exe, nginx_dir, str(tmp_path))
    heading = MSG_VERIFY_OK if ok else MSG_VERIFY_FAIL
    return ok, f"{heading}\n{display}"


def replace_conf(conn: Connection, settings: Settings, payload: str, descr: str = "") -> None:
    data = parse_payload(payload, settings_service.get(conn, "nginxPath"))
    nginx_path = host_env.normalize_host_path(data["nginxPath"]) or data["nginxPath"]
    if not nginx_path:
        raise ValueError(MSG_PATH_NOTICE)

    cert_issues = _cert_preflight(settings, data)
    if cert_issues:
        raise ValueError(_cert_preflight_message("上线已取消", "上线", cert_issues))

    local_nginx_path = host_env.local_path(nginx_path)
    if local_nginx_path.is_dir():
        raise IsADirectoryError(MSG_ERROR_FOLDER)

    # 上线前先备份当前线上文件；备份失败不继续写文件。
    from . import nginx_backup

    nginx_backup.create(conn, settings, str(descr or "").strip() or "上线前备份")
    write_conf_files(settings, str(local_nginx_path), data["nginxContent"], data["subContent"], data["subName"])


# ---------------------------------------------------------------- 路径设置
def save_cmd(
    conn: Connection,
    settings: Settings,
    nginx_path: str | None,
    nginx_exe: str | None,
    nginx_dir: str | None,
) -> dict[str, str | None]:
    nginx_path = handle_path(nginx_path) if nginx_path is not None else None
    nginx_exe = handle_path(nginx_exe) if nginx_exe is not None else None
    nginx_dir = handle_path(nginx_dir) if nginx_dir is not None else None
    host_mode = host_env.enabled(settings)
    if host_mode:
        nginx_path = host_env.normalize_host_path(nginx_path)
        nginx_exe = host_env.normalize_host_path(nginx_exe)
        nginx_dir = host_env.normalize_host_path(nginx_dir)

    def _local(value: str) -> Path:
        return host_env.local_path(value) if host_mode else Path(value)

    if nginx_path and not _local(nginx_path).exists():
        nginx_path = None
    if nginx_dir and not _local(nginx_dir).exists():
        nginx_dir = None
    if nginx_exe and not _local(nginx_exe).exists() and not sanitize_exe(nginx_exe):
        nginx_exe = None
    if nginx_exe and _local(nginx_exe).is_file() and Path(nginx_exe).name.lower() not in SAFE_EXE_NAMES:
        nginx_exe = None

    # 安装目录是路径配置的根：目录为空时，另外两项也必须清空，避免残留旧值
    if not nginx_dir:
        for key in ("nginxPath", "nginxExe", "nginxDir"):
            settings_service.set_value(conn, key, "")
        return {"nginxPath": "", "nginxExe": "", "nginxDir": ""}

    values = {"nginxPath": nginx_path, "nginxExe": nginx_exe, "nginxDir": nginx_dir}
    for key, value in values.items():
        settings_service.set_value(conn, key, value or "")
    return values


def scan_dir(nginx_dir: str) -> dict[str, Any]:
    host_mode = host_env.enabled()
    raw_dir = handle_path(nginx_dir.strip()) or ""
    if host_mode:
        raw_dir = host_env.normalize_host_path(raw_dir) or raw_dir
    directory = host_env.local_path(raw_dir) if host_mode else Path(raw_dir)
    if not directory.is_dir():
        return {"message": f"目录不存在：{raw_dir}", "nginxDir": "", "nginxExe": "", "nginxPath": "", "missingDirs": []}

    if platform.system() == "Windows" and not host_mode:
        exe_names = ["nginx.exe", "sbin/nginx.exe", "bin/nginx.exe"]
    else:
        exe_names = ["sbin/nginx", "nginx", "bin/nginx"]
    conf_names = ["conf/nginx.conf", "nginx.conf", "etc/nginx/nginx.conf"]

    exe = next((str(directory / name) for name in exe_names if (directory / name).is_file()), "")
    conf = next((str(directory / name) for name in conf_names if (directory / name).is_file()), "")
    missing_dirs = [name for name in ("logs", "temp") if not (directory / name).is_dir()]

    if host_mode:
        exe = host_env.host_path(exe) if exe else ""
        conf = host_env.host_path(conf) if conf else ""
    return {
        "nginxDir": raw_dir,
        "nginxExe": exe.replace("\\", "/"),
        "nginxPath": conf.replace("\\", "/"),
        "missingDirs": missing_dirs,
        "message": "" if exe or conf else "目录下没有找到 nginx 可执行文件或 nginx.conf",
    }


# ---------------------------------------------------------------- 进程控制
def nginx_status(settings: Settings | None = None) -> bool:
    if host_env.enabled(settings):
        return host_nginx.discover().running
    if os.name == "nt":
        _, output = exec_service.run(["tasklist"])
        return "nginx.exe" in output.lower()
    _, output = exec_service.run(["ps", "-ef"])
    return "nginx: master process" in output or "nginx: worker process" in output


def reload_nginx(settings: Settings, nginx_exe: str | None, nginx_path: str | None, nginx_dir: str | None) -> tuple[bool, str]:
    if host_env.enabled(settings):
        ok, output = host_nginx.reload_nginx()
        text = MSG_RELOAD_OK if ok else MSG_RELOAD_FAIL
        return ok, text + ("\n" + output if output else "")
    exe = sanitize_exe(nginx_exe)
    resolved = exec_service.resolve_executable(exe) if exe else None
    if not resolved:
        return False, MSG_RELOAD_FAIL + "\n未配置 nginx 可执行文件"

    if not nginx_path:
        return False, MSG_RELOAD_FAIL + "\n" + MSG_PATH_NOTICE

    dir_ = resolve_nginx_dir(settings, exe, nginx_dir)
    ensure_prefix_dirs(dir_)
    args = [resolved, "-s", "reload", "-c", nginx_path]
    if dir_:
        args += ["-p", dir_]

    code, output = exec_service.run(args)
    output = append_path_hint(output, exe, nginx_dir)
    ok = code == 0 and "[error]" not in output and "[emerg]" not in output

    if not ok and "没有在运行" not in output and (
        "The system cannot find the file specified" in output or "nginx.pid" in output or "PID" in output
    ):
        output += "\n可能nginx进程没有启动"

    text = MSG_RELOAD_OK if ok else MSG_RELOAD_FAIL
    return ok, text + "\n命令: " + " ".join(args) + ("\n" + output if output else "")


def run_nginx_cmd(
    cmd: str,
    *,
    exe: str | None,
    nginx_path: str | None,
    nginx_dir: str | None,
) -> tuple[bool, str]:
    if host_env.enabled():
        start_commands = {
            "startNormal",
            "net start nginx",
            "service nginx start",
            "systemctl start nginx",
        }
        stop_commands = {
            "stopNormal",
            "net stop nginx",
            "service nginx stop",
            "systemctl stop nginx",
            "taskkill /f /im nginx.exe",
            "pkill nginx",
        }
        if cmd in start_commands:
            ok, output = host_nginx.start_nginx(
                exe=exe,
                config_path=nginx_path,
                nginx_dir=nginx_dir,
            )
        elif cmd in stop_commands:
            ok, output = host_nginx.stop_nginx()
        else:
            return False, MSG_NOT_ALLOWED
        text = MSG_RUN_OK if ok else MSG_RUN_FAIL
        if output:
            text += "\n" + output
        return ok, text
    exe = sanitize_exe(exe)
    nginx_path = handle_conf(nginx_path)
    dir_ = handle_conf(nginx_dir)
    ensure_prefix_dirs(dir_)

    if not exe:
        return False, MSG_RUN_FAIL + "\n未配置 nginx 可执行文件"

    resolved = exec_service.resolve_executable(exe)
    if not resolved:
        return False, MSG_RUN_FAIL + f"\n找不到可执行文件：{exe}"

    prefix = ["-p", dir_] if dir_ else []
    if cmd == "startNormal":
        args = [resolved, "-c", nginx_path or ""] + prefix
        code, output = exec_service.start_detached(args)
        ok = code == 0
    elif cmd == "stopNormal":
        args = [resolved, "-s", "stop"] + prefix
        code, output = exec_service.run(args)
        ok = code == 0
    else:
        allowed = {
            "net start nginx": ["net", "start", "nginx"],
            "net stop nginx": ["net", "stop", "nginx"],
            "service nginx start": ["service", "nginx", "start"],
            "service nginx stop": ["service", "nginx", "stop"],
            "systemctl start nginx": ["systemctl", "start", "nginx"],
            "systemctl stop nginx": ["systemctl", "stop", "nginx"],
            "taskkill /f /im nginx.exe": ["taskkill", "/f", "/im", "nginx.exe"],
            "pkill nginx": ["pkill", "nginx"],
        }
        args = allowed.get(cmd)
        if args is None:
            return False, MSG_NOT_ALLOWED
        code, output = exec_service.run(args)
        ok = code == 0

    text = "命令: " + " ".join(args) + "\n" + (MSG_RUN_OK if ok else MSG_RUN_FAIL)
    if output:
        text += "\n" + output
    return ok, text
