"""容器直连宿主机模式：宿主文件路径映射与宿主命令包装。

高权限容器（``pid: host`` + ``network_mode: host`` + ``privileged``）把宿主机根文件系统
挂载到 ``/host``，通过 ``nsenter`` 进入宿主命名空间执行 nginx / systemctl / kill / ps。
nginx 路径在页面中配置；控制台自动发现宿主进程信息，并把上传证书、静态站点等容器数据路径
映射到数据卷在宿主机上的挂载源，保证宿主 nginx 配置可以直接读取。

宿主根挂载点固定为 ``/host``（可由 ``NGINXWEBUI_HOST_ROOT`` 覆盖，主要用于测试）；
宿主命令前缀默认 ``nsenter -t 1 -m -u -i -n -p --``（可由 ``NGINXWEBUI_HOST_EXEC_PREFIX``
覆盖，仅测试/特殊环境使用）。数据目录挂载源默认从 ``/proc/self/mountinfo`` 识别，
也可用 ``NGINXWEBUI_HOST_DATA_DIR`` 显式指定。
"""

from __future__ import annotations

import os
import re
import shlex
from functools import lru_cache
from pathlib import Path

DEFAULT_HOST_ROOT = "/host"
DEFAULT_NSENTER = ["nsenter", "-t", "1", "-m", "-u", "-i", "-n", "-p", "--"]
MOUNTINFO_PATH = "/proc/self/mountinfo"
HOST_DATA_ENV = "NGINXWEBUI_HOST_DATA_DIR"
_TRUE = {"1", "true", "yes", "on"}
_MOUNTINFO_ESCAPE = re.compile(r"\\([0-7]{3})")


def enabled(settings=None) -> bool:  # noqa: ANN001
    """当前是否处于容器直连宿主机模式。"""
    if settings is not None and getattr(settings, "host_mode", False):
        return True
    return os.environ.get("NGINXWEBUI_HOST_MODE", "").strip().lower() in _TRUE


def host_root() -> Path:
    return Path(os.environ.get("NGINXWEBUI_HOST_ROOT", DEFAULT_HOST_ROOT))


def _norm(value: str | Path) -> str:
    return str(value or "").replace("\\", "/")


def _is_under(text: str, root: str) -> bool:
    root = root.rstrip("/")
    if not root:
        return False
    return text == root or text.startswith(root + "/")


def _relative_to(text: str, root: str) -> str:
    root = root.rstrip("/")
    if text == root:
        return ""
    return text[len(root) + 1 :]


def _home_path(settings=None) -> str:  # noqa: ANN001
    raw = getattr(settings, "home", "") if settings is not None else os.environ.get("NGINXWEBUI_HOME", "")
    return _norm(raw).rstrip("/")


def _unescape_mountinfo(value: str) -> str:
    return _MOUNTINFO_ESCAPE.sub(lambda match: chr(int(match.group(1), 8)), value)


def _host_data_from_mountinfo(home: str, text: str) -> str:
    """从 mountinfo 中找出容器数据目录对应的宿主机挂载源。

    bind mount 的第 4 个字段是挂载在文件系统内的根路径；Docker 把
    ``./data:/app/data`` 挂进容器时，这里就是宿主机上的真实数据目录。
    """
    home = _norm(home).rstrip("/")
    if not home.startswith("/"):
        return ""
    best: tuple[int, str] | None = None
    for line in text.splitlines():
        fields = line.split()
        if len(fields) < 5:
            continue
        root = _unescape_mountinfo(fields[3])
        mount = _unescape_mountinfo(fields[4])
        mount_root = mount.rstrip("/") or "/"
        # 容器根文件系统、以及把宿主机根目录整个挂进来的项不能代表数据卷位置
        if mount_root == "/" or not root.startswith("/") or root == "/":
            continue
        if not _is_under(home, mount_root):
            continue
        relative = _relative_to(home, mount_root)
        candidate = root.rstrip("/") + ("/" + relative if relative else "")
        if best is None or len(mount_root) > best[0]:
            best = (len(mount_root), candidate or "/")
    return best[1] if best is not None else ""


@lru_cache(maxsize=8)
def _detect_host_data_dir(home: str, mountinfo_path: str) -> str:
    try:
        text = Path(mountinfo_path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return _host_data_from_mountinfo(home, text)


def host_data_dir(settings=None) -> str:  # noqa: ANN001
    """容器数据目录在宿主机上的可见路径；无法确定时返回空串。"""
    if not enabled(settings):
        return ""
    override = os.environ.get(HOST_DATA_ENV, "").strip()
    if override:
        normalized = _norm(override).rstrip("/") or "/"
        if normalized.startswith("/"):
            return normalized
    home = _home_path(settings)
    if not home.startswith("/"):
        return ""
    return _detect_host_data_dir(home, MOUNTINFO_PATH)


def app_host_path(value: str | Path | None, settings=None) -> str:  # noqa: ANN001
    """把容器数据目录内的路径转换为宿主机可见路径。

    宿主机直连模式下 nginx 在宿主机命名空间运行，配置里必须写宿主机路径；
    而上传证书、静态站点、acme 签发结果保存在容器数据目录，需按挂载源转换。
    """
    text = normalize_host_path(_norm(value))
    if not text or not enabled(settings):
        return text or ""
    home = _home_path(settings)
    mapped = host_data_dir(settings).rstrip("/")
    if not home or not mapped or home == mapped:
        return text
    if _is_under(text, home):
        relative = _relative_to(text, home)
        return mapped + ("/" + relative if relative else "")
    return text


def normalize_host_path(value: str | None) -> str | None:
    """把可能误填成容器内 ``/host/...`` 的路径还原为宿主机路径。"""
    if not value or not enabled():
        return value
    text = _norm(value)
    root = _norm(host_root()).rstrip("/")
    if not root or root == "/":
        return text
    if text == root:
        return "/"
    if text.startswith(root + "/"):
        return "/" + text[len(root) + 1 :]
    return text


def local_path(value: str | Path) -> Path:
    """宿主机绝对路径 -> 容器内可读写的挂载路径（宿主根 + 原路径）。"""
    text = _norm(value)
    if not text:
        return Path("")
    if not enabled():
        return Path(text)
    root = host_root()
    root_norm = _norm(root).rstrip("/")
    if root_norm and (text == root_norm or text.startswith(root_norm + "/")):
        return Path(text)
    return root / text.lstrip("/")


def app_local_path(value: str | Path | None, settings=None) -> Path:  # noqa: ANN001
    """把数据目录路径（容器内路径或宿主机路径）解析为容器内可读写的本地路径。

    其它宿主机路径仍按 ``/host`` 挂载解析，保持与 :func:`local_path` 一致。
    """
    text = normalize_host_path(_norm(value))
    if not text:
        return Path("")
    if not enabled(settings):
        return Path(text)
    home = _home_path(settings)
    mapped = host_data_dir(settings).rstrip("/") or "/"
    if home:
        if _is_under(text, home):
            return Path(text)
        if mapped != "/" and _is_under(text, mapped):
            relative = _relative_to(text, mapped)
            return Path(home + ("/" + relative if relative else ""))
    return local_path(text)


def host_path(value: str | Path) -> str:
    """容器内挂载路径 -> 宿主机路径（用于命令参数、配置展示与入库）。"""
    text = str(value or "")
    if not text or not enabled():
        return text
    root_norm = _norm(host_root()).rstrip("/")
    normalized = _norm(text)
    if root_norm and (normalized == root_norm or normalized.startswith(root_norm + "/")):
        rest = normalized[len(root_norm) :].lstrip("/")
        return "/" + rest
    return normalized


def exec_prefix() -> list[str]:
    custom = os.environ.get("NGINXWEBUI_HOST_EXEC_PREFIX", "").strip()
    if custom:
        return shlex.split(custom, posix=True)
    return list(DEFAULT_NSENTER)


def wrap_command(args: list[str]) -> list[str]:
    """宿主模式下把命令包装成在宿主命名空间执行。"""
    if not enabled():
        return [str(item) for item in args]
    return exec_prefix() + [str(item) for item in args]
