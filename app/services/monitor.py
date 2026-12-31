"""系统概览：用 psutil 替代 oshi。"""

from __future__ import annotations

import os
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import psutil
from sqlalchemy import func, select
from sqlalchemy.engine import Connection

from .. import tables as T
from ..config import Settings
from . import exec as exec_service
from . import host_env
from . import host_nginx
from . import logs as logs_service
from . import settings as settings_service
from .conf import sanitize_exe

_UNITS = ["B", "KB", "MB", "GB", "TB", "PB"]
_DAY_MS = 24 * 60 * 60 * 1000
_BACKUP_STALE_DAYS = 7
_CERT_WARN_DAYS = 7
_CERT_NOTICE_DAYS = 30
_MISSING = object()
_LEVEL_ORDER = {"danger": 0, "warning": 1, "info": 2}


def format_bytes(value: float) -> str:
    """与 Hutool ``FormatUtil.formatBytes`` 类似的 1024 进制格式。"""
    size = float(value)
    for unit in _UNITS:
        if size < 1024 or unit == _UNITS[-1]:
            return f"{size:.2f} {unit}"
        size /= 1024
    return f"{size:.2f} {_UNITS[-1]}"


def load_info() -> dict:
    memory = psutil.virtual_memory()
    used = memory.total - memory.available

    try:
        cpu_ratio = psutil.cpu_percent(interval=0.2)
    except Exception:  # noqa: BLE001
        cpu_ratio = 0.0

    physical = psutil.cpu_count(logical=False) or psutil.cpu_count() or 1
    logical = psutil.cpu_count(logical=True) or physical
    try:
        boot_time = psutil.boot_time()
    except Exception:  # noqa: BLE001
        boot_time = 0.0

    return {
        "cpuRatio": f"{cpu_ratio:.2f}%",
        "memRatio": f"{(used / memory.total * 100) if memory.total else 0:.2f}%",
        "usedMemory": format_bytes(used),
        "totalMemorySize": format_bytes(memory.total),
        "cpuCount": int(physical),
        "threadCount": int(logical),
        "uptimeSeconds": int(max(0, time.time() - boot_time)) if boot_time else None,
        "bootTime": datetime.fromtimestamp(boot_time).strftime("%Y-%m-%d %H:%M:%S") if boot_time else "",
    }


class MonitorCache:
    """慢数据缓存；按 app 实例持有，避免测试之间串数据。"""

    def __init__(self, ttl: float = 30.0) -> None:
        self.ttl = max(0.0, float(ttl))
        self._lock = threading.Lock()
        self._entries: dict[str, tuple[float, Any]] = {}

    def get(self, key: str) -> Any:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return _MISSING
            expires, value = entry
            if expires <= time.monotonic():
                self._entries.pop(key, None)
                return _MISSING
            return value

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self._entries[key] = (time.monotonic() + self.ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(float(text))
    except (TypeError, ValueError):
        return None


def _nginx_processes() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        iterator = psutil.process_iter(["pid", "name", "create_time", "cmdline"])
    except psutil.Error:
        return items
    for proc in iterator:
        try:
            info = proc.info
            name = str(info.get("name") or "").lower()
            if "nginx" not in name and "openresty" not in name:
                continue
            cmdline = info.get("cmdline") or []
            items.append(
                {
                    "pid": int(info.get("pid") or 0),
                    "name": name,
                    "createTime": info.get("create_time"),
                    "cmdline": " ".join(str(part) for part in cmdline).lower(),
                }
            )
        except (psutil.Error, KeyError, TypeError, ValueError):
            continue
    return items


def _nginx_version(conn: Connection, cache: MonitorCache) -> str:
    cached = cache.get("nginx_version")
    if cached is not _MISSING:
        return str(cached)
    version = ""
    try:
        raw = str(settings_service.get(conn, "nginxExe") or "")
        exe = sanitize_exe(raw)
        resolved = exec_service.resolve_executable(exe) if exe else None
        if resolved:
            _, output = exec_service.run([resolved, "-v"], timeout=5)
            match = re.search(r"(?:nginx|openresty)/([^\s)]+)", output, re.I)
            if match:
                version = match.group(1)
    except Exception:  # noqa: BLE001
        version = ""
    cache.set("nginx_version", version)
    return version


def _nginx_info(conn: Connection, cache: MonitorCache, now_sec: float) -> dict[str, Any]:
    config_path = str(settings_service.get(conn, "nginxPath") or "")
    if host_env.enabled():
        info = host_nginx.discover()
        return {
            "running": info.running,
            "pid": info.master_pid,
            "uptimeSeconds": info.uptime_seconds,
            "version": info.version,
            "workers": info.workers,
            "configPath": info.config_path or config_path,
        }
    processes = _nginx_processes()
    if not processes:
        return {
            "running": False,
            "pid": None,
            "uptimeSeconds": None,
            "version": _nginx_version(conn, cache),
            "workers": 0,
            "configPath": config_path,
        }

    master = next((item for item in processes if "master process" in item["cmdline"]), None)
    if master is None:
        master = min(
            processes,
            key=lambda item: float(item["createTime"])
            if isinstance(item["createTime"], (int, float))
            else float("inf"),
        )
    workers = sum(1 for item in processes if "worker process" in item["cmdline"])
    if workers == 0:
        workers = max(0, len(processes) - 1)
    create_time = master.get("createTime")
    uptime = (
        max(0, int(now_sec - float(create_time)))
        if isinstance(create_time, (int, float))
        else None
    )
    return {
        "running": True,
        "pid": master.get("pid") or None,
        "uptimeSeconds": uptime,
        "version": _nginx_version(conn, cache),
        "workers": int(workers),
        "configPath": config_path,
    }


def _dir_size(path: Path | None) -> int:
    if path is None:
        return 0
    try:
        if not path.is_dir():
            return 0
    except OSError:
        return 0
    total = 0
    for root, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [name for name in dirs if not os.path.islink(os.path.join(root, name))]
        for name in files:
            file_path = os.path.join(root, name)
            try:
                if os.path.islink(file_path):
                    continue
                total += os.path.getsize(file_path)
            except OSError:
                continue
    return total


def _disk_stats(conn: Connection, settings: Settings) -> dict[str, Any]:
    data_bytes = _dir_size(settings.home)
    logs_dir = logs_service.logs_dir(conn)
    log_bytes = _dir_size(host_env.local_path(logs_dir) if logs_dir is not None else None)
    try:
        usage = psutil.disk_usage(str(settings.home))
        free_bytes = int(usage.free)
        total_bytes = int(usage.total)
        used_percent = round(float(usage.percent), 1)
    except (psutil.Error, OSError):
        free_bytes = 0
        total_bytes = 0
        used_percent = 0.0
    return {
        "dataBytes": int(data_bytes),
        "logBytes": int(log_bytes),
        "freeBytes": free_bytes,
        "totalBytes": total_bytes,
        "usedPercent": used_percent,
    }


def _cert_stats(conn: Connection, now_ms: int) -> dict[str, int]:
    rows = conn.execute(select(T.cert.c.end_time, T.cert.c.make_time, T.cert.c.type)).all()
    total = len(rows)
    expired = 0
    expiring7 = 0
    expiring30 = 0
    for end_time, make_time, cert_type in rows:
        end_ms = _to_int(end_time)
        if not end_ms and _to_int(cert_type) != 1:
            make_ms = _to_int(make_time)
            if make_ms:
                # 与证书列表保持一致：自动签发的证书按签发时间 + 90 天估算到期
                end_ms = make_ms + 90 * _DAY_MS
        if not end_ms:
            continue
        if end_ms < now_ms:
            expired += 1
        elif end_ms - now_ms <= _CERT_WARN_DAYS * _DAY_MS:
            expiring7 += 1
        elif end_ms - now_ms <= _CERT_NOTICE_DAYS * _DAY_MS:
            expiring30 += 1
    return {
        "total": int(total),
        "expiring7": expiring7,
        "expiring30": expiring30,
        "expired": expired,
    }


def _backup_stats(conn: Connection) -> dict[str, Any]:
    nginx_count, nginx_last = conn.execute(
        select(func.count(), func.max(T.bak.c.time)).select_from(T.bak)
    ).one()
    db_count, db_last = conn.execute(
        select(func.count(), func.max(T.db_bak.c.time)).select_from(T.db_bak)
    ).one()
    return {
        "nginxLastTime": str(nginx_last or ""),
        "dbLastTime": str(db_last or ""),
        "nginxCount": int(nginx_count or 0),
        "dbCount": int(db_count or 0),
    }


def _asset_enabled(value: Any) -> bool:
    """与配置生成器一致：历史数据缺少 enable 时按启用处理。"""
    return value is None or str(value).strip().lower() not in {"false", "0", "no", "off"}


def _asset_stats(conn: Connection) -> dict[str, Any]:
    """已接入资产数量：代理、负载均衡、站点、证书、模板与访问控制名单。"""
    reverse_total = reverse_enabled = 0
    layer4_total = layer4_enabled = 0
    for proxy_type, enable in conn.execute(select(T.server.c.proxy_type, T.server.c.enable)):
        kind = str(proxy_type if proxy_type is not None else "").strip() or "0"
        if kind == "0":
            reverse_total += 1
            reverse_enabled += int(_asset_enabled(enable))
        elif kind in {"1", "2"}:
            layer4_total += 1
            layer4_enabled += int(_asset_enabled(enable))

    forward_rows = conn.execute(select(T.forward.c.enable)).all()
    forward_total = len(forward_rows)
    forward_enabled = sum(1 for (enable,) in forward_rows if _asset_enabled(enable))

    upstream_http = upstream_stream = upstream_enabled = 0
    for proxy_type, enable in conn.execute(select(T.upstream.c.proxy_type, T.upstream.c.enable)):
        kind = str(proxy_type if proxy_type is not None else "").strip() or "0"
        if kind == "1":
            upstream_stream += 1
        else:
            upstream_http += 1
        upstream_enabled += int(_asset_enabled(enable))
    upstream_total = upstream_http + upstream_stream
    upstream_nodes = int(
        conn.execute(select(func.count()).select_from(T.upstream_server)).scalar_one() or 0
    )

    cert_rows = conn.execute(select(T.cert.c.auto_renew)).all()
    cert_total = len(cert_rows)
    cert_auto_renew = sum(
        1
        for (value,) in cert_rows
        if str(value or "").strip().lower() in {"1", "true", "yes", "on"}
    )

    ip_lists = int(conn.execute(select(func.count()).select_from(T.deny_allow)).scalar_one() or 0)
    users = int(conn.execute(select(func.count()).select_from(T.password)).scalar_one() or 0)

    return {
        "reverseProxy": {"total": reverse_total, "enabled": reverse_enabled},
        "forwardProxy": {"total": forward_total, "enabled": forward_enabled},
        "layer4Proxy": {"total": layer4_total, "enabled": layer4_enabled},
        "upstream": {
            "total": upstream_total,
            "enabled": upstream_enabled,
            "http": upstream_http,
            "stream": upstream_stream,
            "nodes": upstream_nodes,
        },
        "www": {
            "total": int(conn.execute(select(func.count()).select_from(T.www)).scalar_one() or 0)
        },
        "cert": {"total": cert_total, "autoRenew": cert_auto_renew},
        "template": {
            "total": int(conn.execute(select(func.count()).select_from(T.template)).scalar_one() or 0)
        },
        "access": {"total": ip_lists + users, "ipLists": ip_lists, "users": users},
    }


def _slow_stats(conn: Connection, settings: Settings, now_ms: int) -> dict[str, Any]:
    now_dt = datetime.fromtimestamp(now_ms / 1000)
    cutoff = (now_dt - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
    failed = conn.execute(
        select(func.count())
        .select_from(T.operation_log)
        .where(T.operation_log.c.time >= cutoff, T.operation_log.c.result == "失败")
    ).scalar_one()
    return {
        "disk": _disk_stats(conn, settings),
        "certs": _cert_stats(conn, now_ms),
        "backups": _backup_stats(conn),
        "failedOperations": int(failed or 0),
    }


def _parse_time(value: str | None) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _alert(level: str, title: str, detail: str = "", link: str = "") -> dict[str, str]:
    return {"level": level, "title": title, "detail": detail, "link": link}


def _backup_alert(label: str, last: str, now_dt: datetime) -> dict[str, str] | None:
    link = "/backup"
    if not last:
        return _alert("warning", f"还没有{label}", "尚未创建备份", link)
    last_dt = _parse_time(last)
    if last_dt is None:
        return None
    if now_dt - last_dt > timedelta(days=_BACKUP_STALE_DAYS):
        return _alert("warning", f"{label}已超过 {_BACKUP_STALE_DAYS} 天", f"最近一次：{last}", link)
    return None


def _build_alerts(nginx: dict[str, Any], slow: dict[str, Any], now_ms: int) -> list[dict[str, str]]:
    alerts: list[dict[str, str]] = []
    certs = slow["certs"]
    if certs["expired"] > 0:
        alerts.append(_alert("danger", f"{certs['expired']} 张证书已过期", "请前往证书管理处理", "/cert"))
    if certs["expiring7"] > 0:
        alerts.append(
            _alert("warning", f"{certs['expiring7']} 张证书将在 7 天内到期", "建议尽快续签", "/cert")
        )
    if not nginx.get("running"):
        alerts.append(_alert("danger", "nginx 未运行", "进程未启动或已退出", "/conf"))

    now_dt = datetime.fromtimestamp(now_ms / 1000)
    backups = slow["backups"]
    for label, last in (
        ("线上配置备份", backups.get("nginxLastTime") or ""),
        ("数据库备份", backups.get("dbLastTime") or ""),
    ):
        alert = _backup_alert(label, last, now_dt)
        if alert:
            alerts.append(alert)

    disk = slow["disk"]
    if disk["totalBytes"] > 0:
        free_percent = max(0.0, 100.0 - float(disk["usedPercent"]))
        if free_percent < 5:
            alerts.append(
                _alert("danger", "磁盘剩余空间不足 5%", f"剩余 {free_percent:.1f}%")
            )
        elif free_percent < 10:
            alerts.append(
                _alert("warning", "磁盘剩余空间低于 10%", f"剩余 {free_percent:.1f}%")
            )

    if slow["failedOperations"] > 0:
        alerts.append(
            _alert(
                "warning",
                f"最近 24 小时有 {slow['failedOperations']} 条操作失败",
                "请到操作记录查看",
                "/operation",
            )
        )
    alerts.sort(key=lambda item: _LEVEL_ORDER.get(item["level"], 9))
    return alerts


def summary(
    conn: Connection,
    settings: Settings,
    cache: MonitorCache | None = None,
    *,
    now_ms: int | None = None,
) -> dict[str, Any]:
    """概览页聚合数据：快数据（资源/nginx 进程）实时采样，慢数据走缓存。"""
    cache = cache if cache is not None else MonitorCache(ttl=0)
    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    load = load_info()
    nginx = _nginx_info(conn, cache, now_ms / 1000)

    slow = cache.get("summary_slow")
    if slow is _MISSING:
        slow = _slow_stats(conn, settings, now_ms)
        cache.set("summary_slow", slow)

    return {
        "load": load,
        "nginx": nginx,
        "disk": slow["disk"],
        "certs": slow["certs"],
        "backups": slow["backups"],
        # 资产数量随配置保存即时变化，不放进慢数据缓存
        "assets": _asset_stats(conn),
        "alerts": _build_alerts(nginx, slow, now_ms),
    }
