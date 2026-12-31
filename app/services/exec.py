"""子进程执行：统一「参数数组 + 超时」，不经过 shell。

这是 Python 版相对 Java 版的一处安全改进：Java 用字符串拼 `RuntimeUtil.exec`，
证书域名 / nginxExe 都可能被注入；这里只接受 argv 列表。
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import host_env

TIMEOUT = 30
START_TIMEOUT = 10


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8", "gbk"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def resolve_executable(exe: str) -> str | None:
    """把 ``nginx`` / ``D:\\nginx\\nginx.exe`` 解析成可执行路径。"""
    exe = (exe or "").strip().strip('"')
    if not exe:
        return None
    if host_env.enabled():
        # 宿主路径通过 /host 挂载检查；真正执行时交给 nsenter 在宿主机上运行
        normalized = host_env.normalize_host_path(exe) or exe
        if host_env.local_path(normalized).is_file():
            return normalized
        # /host 视角可能看不到绝对符号链接或独立挂载下的文件；
        # 再由宿主机命名空间确认可执行性，避免“文件存在却提示未配置”。
        if normalized.startswith("/"):
            code, _ = run(["/bin/sh", "-c", 'test -x "$1"', "sh", normalized], timeout=6)
            if code == 0:
                return normalized
        return None
    candidate = Path(exe)
    if candidate.is_file():
        return str(candidate)
    found = shutil.which(exe)
    return found


def _run_argv(argv: list[str], args: list[str], *, timeout: int) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        return 127, str(exc)
    except subprocess.TimeoutExpired:
        return 124, f"命令执行超时（{timeout}s）: {' '.join(args)}"

    output = _decode((completed.stdout or b"") + (completed.stderr or b""))
    return completed.returncode, output


def run(args: list[str], *, timeout: int = TIMEOUT) -> tuple[int, str]:
    """同步执行并合并 stdout/stderr。"""
    return _run_argv(host_env.wrap_command(args), args, timeout=timeout)


def run_local(args: list[str], *, timeout: int = TIMEOUT) -> tuple[int, str]:
    """不经宿主机命名空间，直接在容器内执行命令（仅用于宿主模式的兜底探测）。"""
    return _run_argv([str(item) for item in args], args, timeout=timeout)


def start_detached(args: list[str]) -> tuple[int, str]:
    """Windows 下启动 nginx 需要脱离当前控制台，否则会挂住调用方。"""
    if os.name != "nt":
        return run(args, timeout=START_TIMEOUT)

    argv = host_env.wrap_command(args)
    flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(  # noqa: S603
            argv,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            creationflags=flags,
            close_fds=True,
        )
    except OSError as exc:
        return 1, str(exc)
    return 0, ""


def run_shellless(args: list[str], *, timeout: int = TIMEOUT) -> tuple[bool, str]:
    code, output = run(args, timeout=timeout)
    return code == 0, output
