"""宿主机 nginx 的进程发现与控制（高权限容器直连模式）。

容器通过 ``nsenter`` 在宿主机命名空间执行 ``ps`` / ``nginx`` / ``kill`` / ``systemctl``，
通过 ``/host`` 挂载读写宿主机配置。路径设置与普通模式一致，由用户填写并自动检测。
"""

from __future__ import annotations

import os
import re
import shlex
import time
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from . import exec as exec_service
from . import host_env

COMMON_EXE = (
    "/usr/sbin/nginx",
    "/usr/local/nginx/sbin/nginx",
    "/usr/local/openresty/nginx/sbin/nginx",
    "/usr/local/openresty/bin/openresty",
    "/usr/local/sbin/nginx",
    "/usr/local/bin/nginx",
    "/usr/bin/nginx",
    "/usr/bin/openresty",
    "/sbin/nginx",
    "/opt/nginx/sbin/nginx",
    "/opt/openresty/nginx/sbin/nginx",
    "/opt/openresty/bin/openresty",
    "/www/server/nginx/sbin/nginx",
    "/www/server/openresty/nginx/sbin/nginx",
    "/snap/bin/nginx",
)
COMMON_CONF = (
    "/etc/nginx/nginx.conf",
    "/usr/local/nginx/conf/nginx.conf",
    "/usr/local/openresty/nginx/conf/nginx.conf",
    "/www/server/nginx/conf/nginx.conf",
    "/opt/nginx/conf/nginx.conf",
)
_PROCESS_RE = re.compile(r"(?:nginx|openresty)(?::|\s|$)")
_MASTER_RE = re.compile(r"(?:nginx|openresty):\s*master process\s+(.*)$")
_VERSION_RE = re.compile(r"(?:nginx|openresty)/([^\s)]+)", re.I)
_PREFIX_RE = re.compile(r"--prefix=([^\s]+)")
_CONF_PATH_RE = re.compile(r"--conf-path=([^\s]+)")

_probe_cache: dict[str, tuple[float, dict[str, str]]] = {}
_version_cache: dict[str, tuple[float, str]] = {}


@dataclass
class HostNginx:
    running: bool = False
    master_pid: int | None = None
    workers: int = 0
    uptime_seconds: int | None = None
    version: str = ""
    exe: str = ""
    config_path: str = ""
    prefix: str = ""
    processes: list[dict[str, Any]] = field(default_factory=list)


def _normalize(path: str | None) -> str:
    return host_env.normalize_host_path(str(path or "").strip()) or ""


def _host_is_file(path: str | None) -> bool:
    text = _normalize(path)
    if not text:
        return False
    return host_env.local_path(text).is_file()


def _host_is_dir(path: str | None) -> bool:
    text = _normalize(path)
    if not text:
        return False
    return host_env.local_path(text).is_dir()


def _host_dir(path: str) -> str:
    text = _normalize(path)
    if not text:
        return ""
    return str(Path(text.replace("\\", "/")).parent)


def _run(args: list[str], timeout: int = 10) -> tuple[int, str]:
    return exec_service.run(args, timeout=timeout)


def _run_local(args: list[str], timeout: int = 10) -> tuple[int, str]:
    return exec_service.run_local(args, timeout=timeout)


def _parse_ps(output: str, has_etimes: bool) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for line in output.splitlines():
        text = line.strip()
        if not text:
            continue
        try:
            if has_etimes:
                pid_text, etimes_text, args = text.split(None, 2)
                pid = int(pid_text)
                etimes = int(float(etimes_text))
            else:
                pid_text, args = text.split(None, 1)
                pid = int(pid_text)
                etimes = None
        except (ValueError, IndexError):
            continue
        lower = args.lower()
        if not _PROCESS_RE.search(lower):
            continue
        items.append({"pid": pid, "args": args, "lower": lower, "etimes": etimes})
    return items


def _host_processes() -> list[dict[str, Any]]:
    """读取宿主机进程表。

    不能写成 ``ps -eo pid=,args=``：CentOS 7 自带的 procps-ng 3.3.10 会把
    逗号后面的 ``args=`` 当成单个列名的一部分，只输出 PID 与字面表头，导致
    永远识别不到 nginx。必须拆成多个 ``-o``，并在宿主机 ``ps`` 不支持 ``etimes``
    时降级为 ``pid + args``。若宿主命名空间执行失败，再直接用容器内的 ``ps``
    （compose 使用 ``pid: host``，容器与宿主机共享进程表）兜底。
    """
    wrapped_attempts = (
        (["ps", "-e", "-o", "pid=", "-o", "etimes=", "-o", "args="], True),
        (["ps", "-e", "-o", "pid=", "-o", "args="], False),
    )
    wrapped_ok = False
    for args, has_etimes in wrapped_attempts:
        code, output = _run(args, timeout=8)
        if code != 0:
            continue
        wrapped_ok = True
        if output.strip():
            items = _parse_ps(output, has_etimes=has_etimes)
            if items:
                return items
    # 只有宿主命名空间命令本身失败时才降级到容器内 ps；如果宿主 ps 正常返回
    # 且没有 nginx 进程，说明 nginx 确实未运行，不能再用容器视角重复判断。
    if not wrapped_ok:
        for args, has_etimes in wrapped_attempts:
            code, output = _run_local(args, timeout=8)
            if code != 0 or not output.strip():
                continue
            items = _parse_ps(output, has_etimes=has_etimes)
            if items:
                return items
    return []


def _proc_age_seconds(pid: int | None) -> int | None:
    """兼容没有 etimes 的旧版 ps：从 /proc/<pid>/stat 计算进程运行时长。"""
    if not pid:
        return None
    try:
        uptime = float(Path("/proc/uptime").read_text(encoding="ascii").split()[0])
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
        fields = stat.rsplit(")", 1)[1].split()
        start_ticks = int(fields[19])
        hz = os.sysconf("SC_CLK_TCK")
        if hz <= 0:
            return None
        return max(0, int(uptime - start_ticks / hz))
    except (OSError, ValueError, IndexError, AttributeError):
        return None


_HOST_FIND_SCRIPT = """
for p in "$@"; do
  if [ -x "$p" ]; then printf '%s\\n' "$p"; exit 0; fi
done
for name in nginx openresty tengine; do
  p=$(command -v "$name" 2>/dev/null) || continue
  if [ -x "$p" ]; then printf '%s\\n' "$p"; exit 0; fi
done
exit 1
"""


def _host_proc_exe(pid: int | None) -> str:
    """从宿主机进程的 /proc/<pid>/exe 读取实际可执行文件路径。"""
    if not pid:
        return ""
    target = ""
    code, output = _run(["readlink", "-f", f"/proc/{pid}/exe"], timeout=6)
    if code == 0 and output.strip():
        target = output.strip().splitlines()[-1].strip()
    if not target:
        try:
            target = os.readlink(f"/proc/{pid}/exe")
        except OSError:
            target = ""
    if target.endswith(" (deleted)"):
        target = target[: -len(" (deleted)")]
    if not target.startswith("/"):
        return ""
    return _normalize(target)


def _host_find_executable(candidates: list[str]) -> str:
    """在宿主机命名空间按候选路径与 PATH 查找可执行文件。

    ``/host`` 挂载视角可能受绝对符号链接或独立挂载影响；在宿主机命名空间里
    直接执行 ``test -x`` 才能确认实际可执行路径（例如 NAS 上的 /usr/sbin/nginx
    可能是指向其他位置的符号链接）。
    """
    paths = [path for path in dict.fromkeys(candidates) if path.startswith("/")]
    code, output = _run(
        ["/bin/sh", "-c", _HOST_FIND_SCRIPT, "sh", *paths], timeout=10
    )
    if code != 0 and not output.strip():
        return ""
    for line in output.splitlines():
        text = line.strip()
        if text.startswith("/"):
            return _normalize(text)
    return ""


def _resolve_exe(candidate: str | None, pid: int | None = None) -> str:
    raw: list[str] = []

    def add(value: str | None) -> None:
        text = _normalize(value or "")
        if text and text not in raw:
            raw.append(text)

    add(candidate)
    for path in raw:
        if _host_is_file(path):
            return path

    # 进程标题里可能只有 nginx（没有完整路径）或路径已失效，改读 /proc/<pid>/exe
    proc_exe = _host_proc_exe(pid)
    if proc_exe:
        add(proc_exe)
        if _host_is_file(proc_exe):
            return proc_exe

    for path in COMMON_EXE:
        if _host_is_file(path):
            return path

    # /host 中不可见（符号链接、独立挂载等）或 nginx 不在常见路径时，交给宿主机命名空间查找
    candidates = [path for path in raw if path.startswith("/")]
    candidates.extend(path for path in COMMON_EXE if path not in candidates)
    return _host_find_executable(candidates)


def _probe(exe: str) -> dict[str, str]:
    """读取 nginx -V 的编译路径信息（带缓存）。"""
    now = time.monotonic()
    cached = _probe_cache.get(exe)
    if cached and now - cached[0] < 60:
        return cached[1]
    code, output = _run([exe, "-V"], timeout=8)
    info: dict[str, str] = {"prefix": "", "conf_path": "", "version": ""}
    if code == 0 or output:
        prefix = _PREFIX_RE.search(output)
        conf = _CONF_PATH_RE.search(output)
        version = _VERSION_RE.search(output)
        info["prefix"] = _normalize(prefix.group(1)) if prefix else ""
        info["conf_path"] = _normalize(conf.group(1)) if conf else ""
        info["version"] = version.group(1) if version else ""
    _probe_cache[exe] = (now, info)
    return info


def _version(exe: str) -> str:
    if not exe:
        return ""
    info = _probe(exe)
    if info.get("version"):
        return info["version"]
    now = time.monotonic()
    cached = _version_cache.get(exe)
    if cached and now - cached[0] < 60:
        return cached[1]
    _, output = _run([exe, "-v"], timeout=5)
    match = _VERSION_RE.search(output)
    version = match.group(1) if match else ""
    _version_cache[exe] = (now, version)
    return version


def _master_details(item: dict[str, Any]) -> tuple[str, str, str]:
    """从 ps 的 args 中解析可执行文件、-c 配置路径、-p 前缀。"""
    args = str(item.get("args") or "")
    match = _MASTER_RE.search(args)
    if match:
        rest = match.group(1)
    elif "master process" in args.lower():
        rest = args
    else:
        rest = args
    try:
        tokens = shlex.split(rest)
    except ValueError:
        tokens = rest.split()
    exe = ""
    config = ""
    prefix = ""
    index = 0
    if tokens and _PROCESS_RE.search(tokens[0].lower()):
        exe = _normalize(tokens[0])
        index = 1
    while index < len(tokens):
        token = tokens[index]
        if token == "-c" and index + 1 < len(tokens):
            config = _normalize(tokens[index + 1])
            index += 2
            continue
        if token.startswith("-c") and len(token) > 2:
            config = _normalize(token[2:])
            index += 1
            continue
        if token == "-p" and index + 1 < len(tokens):
            prefix = _normalize(tokens[index + 1])
            index += 2
            continue
        if token.startswith("-p") and len(token) > 2:
            prefix = _normalize(token[2:])
            index += 1
            continue
        if token == "-g" and index + 1 < len(tokens):
            index += 2
            continue
        index += 1
    return exe, config, prefix


def _prefix_from_exe(exe: str) -> str:
    """从 ``<prefix>/sbin/nginx`` 或 ``<prefix>/bin/nginx`` 推导安装前缀。"""
    text = str(exe or "").replace("\\", "/")
    if not text.startswith("/"):
        return ""
    path = PurePosixPath(text)
    if path.name not in {"nginx", "openresty", "tengine"} or path.parent.name not in {"sbin", "bin"}:
        return ""
    return str(path.parent.parent)


def _resolve_config(exe: str, explicit_config: str, explicit_prefix: str) -> tuple[str, str]:
    """返回 (config_path, prefix)，均使用宿主机路径。"""
    probe = _probe(exe) if exe else {}
    prefix = explicit_prefix or probe.get("prefix") or _prefix_from_exe(exe)
    candidates: list[str] = []
    if explicit_config:
        candidates.append(explicit_config)
    if prefix:
        candidates.extend([f"{prefix}/conf/nginx.conf", f"{prefix}/nginx.conf", f"{prefix}/etc/nginx/nginx.conf"])
    if probe.get("conf_path"):
        candidates.append(probe["conf_path"])
    candidates.extend(COMMON_CONF)
    config = next((item for item in candidates if _host_is_file(item)), "")
    if not config:
        config = next((item for item in candidates if item), "")
    if not prefix and config:
        normalized = config.replace("\\", "/")
        if normalized.endswith("/conf/nginx.conf"):
            prefix = _host_dir(_host_dir(config))
        else:
            prefix = _host_dir(config)
    return _normalize(config), _normalize(prefix)


def discover() -> HostNginx:
    """发现宿主机 nginx 进程信息，并解析可执行文件与配置（用于状态与进程控制）。"""
    processes = _host_processes()
    master = next((item for item in processes if "master process" in item["lower"]), None)
    if master is None and processes:
        master = next(
            (item for item in processes if "worker process" not in item["lower"]),
            processes[0],
        )
    workers = sum(1 for item in processes if "worker process" in item["lower"])

    exe = ""
    config = ""
    prefix = ""
    if master is not None:
        exe, config, prefix = _master_details(master)
    exe = _resolve_exe(exe, int(master["pid"]) if master is not None else None)
    uptime = None
    if master is not None:
        etimes = master.get("etimes")
        uptime = int(etimes) if etimes is not None else _proc_age_seconds(int(master["pid"]))
    info = HostNginx(
        running=master is not None,
        master_pid=int(master["pid"]) if master is not None else None,
        workers=workers,
        uptime_seconds=uptime,
        version=_version(exe) if exe else "",
        exe=exe,
        config_path="",
        prefix="",
        processes=processes,
    )
    config, prefix = _resolve_config(exe, config, prefix)
    info.config_path = config
    info.prefix = prefix
    return info


def info_dict(info: HostNginx | None = None) -> dict[str, Any]:
    info = info or discover()
    return {
        "running": info.running,
        "pid": info.master_pid,
        "workers": info.workers,
        "uptimeSeconds": info.uptime_seconds,
        "version": info.version,
        "exe": info.exe,
        "configPath": info.config_path,
        "prefix": info.prefix,
    }


def _wait_running(expected: bool, timeout: float = 6.0) -> bool:
    deadline = time.monotonic() + timeout
    while True:
        if discover().running is expected:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.3)


def _configured_exe(value: str | None) -> str:
    text = _normalize(value)
    if not text:
        return ""
    if _host_is_file(text):
        return text
    return _host_find_executable([text])


def _configured_file(value: str | None) -> str:
    text = _normalize(value)
    return text if text and _host_is_file(text) else ""


def _configured_dir(value: str | None) -> str:
    text = _normalize(value)
    return text if text and _host_is_dir(text) else ""


def start_nginx(
    exe: str | None = None,
    config_path: str | None = None,
    nginx_dir: str | None = None,
) -> tuple[bool, str]:
    """启动宿主机 nginx：优先宿主 systemd/service，失败则直接执行宿主 nginx。

    ``exe`` / ``config_path`` / ``nginx_dir`` 来自页面「路径设置」；nginx 未运行时
    宿主机进程探测不到路径，直接启动必须优先使用用户保存的宿主机路径。
    """
    info = discover()
    if info.running:
        return True, "宿主机 nginx 已在运行"
    outputs: list[str] = []
    if _host_is_dir("/run/systemd/system"):
        code, output = _run(["systemctl", "start", "nginx"], timeout=30)
        if output:
            outputs.append(output)
        if code == 0 and _wait_running(True):
            return True, "\n".join(outputs)
    elif _host_is_file("/etc/init.d/nginx"):
        code, output = _run(["service", "nginx", "start"], timeout=30)
        if output:
            outputs.append(output)
        if code == 0 and _wait_running(True):
            return True, "\n".join(outputs)
    saved_exe = _configured_exe(exe)
    saved_config = _configured_file(config_path)
    saved_dir = _configured_dir(nginx_dir)
    start_exe = saved_exe or info.exe
    start_config = saved_config or info.config_path
    start_prefix = saved_dir or info.prefix
    if not start_config and start_prefix:
        for candidate in (f"{start_prefix}/conf/nginx.conf", f"{start_prefix}/nginx.conf"):
            if _host_is_file(candidate):
                start_config = candidate
                break
    if not start_exe or not start_config:
        return False, "\n".join(
            outputs
            + [
                "未发现可用的宿主机 nginx 可执行文件或 nginx.conf；"
                "请先在「路径设置」中填写宿主机安装目录并执行自动检测"
            ]
        )
    args = [start_exe, "-c", start_config]
    if start_prefix:
        args += ["-p", start_prefix]
    code, output = exec_service.start_detached(args)
    if output:
        outputs.append(output)
    if code == 0 and _wait_running(True):
        return True, "\n".join(outputs)
    return False, "\n".join(outputs + ["宿主机 nginx 启动失败"])


def stop_nginx() -> tuple[bool, str]:
    info = discover()
    if not info.running or info.master_pid is None:
        return True, "宿主机 nginx 未运行"
    outputs: list[str] = []
    if _host_is_dir("/run/systemd/system"):
        code, output = _run(["systemctl", "stop", "nginx"], timeout=30)
        if output:
            outputs.append(output)
        if code == 0 and _wait_running(False):
            return True, "\n".join(outputs)
    elif _host_is_file("/etc/init.d/nginx"):
        code, output = _run(["service", "nginx", "stop"], timeout=30)
        if output:
            outputs.append(output)
        if code == 0 and _wait_running(False):
            return True, "\n".join(outputs)
    code, output = _run(["kill", "-TERM", str(info.master_pid)], timeout=10)
    if output:
        outputs.append(output)
    if code != 0:
        return False, "\n".join(outputs) or "无法向宿主机 nginx 发送停止信号"
    if _wait_running(False):
        return True, "\n".join(outputs)
    return False, "\n".join(outputs + ["宿主机 nginx 停止超时"])


def reload_nginx() -> tuple[bool, str]:
    info = discover()
    if not info.running or info.master_pid is None:
        return False, "宿主机 nginx 未运行，无法重载"
    code, output = _run(["kill", "-HUP", str(info.master_pid)], timeout=10)
    if code != 0:
        return False, output or "无法向宿主机 nginx 发送重载信号"
    return True, output
