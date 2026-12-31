"""nginx 日志：默认目录扫描、实时增量读取、历史查询。

日志默认取 nginx 安装目录下的 ``logs/``：
- 安装目录优先用设置里的 ``nginxDir``；
- 没填时从 ``nginxExe`` / ``nginxPath`` 反推；
- 不再要求用户手工登记日志路径。
"""

from __future__ import annotations

import gzip
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..repo import Repo
from ..serialize import row_to_json
from ..nginx.builder import (
    FORWARD_DEFAULT_ACCESS_LOG,
    FORWARD_DEFAULT_ERROR_LOG,
    STREAM_DEFAULT_ACCESS_LOG,
    STREAM_DEFAULT_ERROR_LOG,
    _log_with_port,
)
from . import host_env
from . import settings as settings_service

MAX_LINES = 500
MAX_STATES = 200
MAX_INITIAL_BYTES = 256 * 1024
MAX_READ_BYTES = 512 * 1024
MAX_HISTORY_BYTES = 8 * 1024 * 1024

_lock = threading.Lock()


@dataclass
class _TailState:
    path: str
    offset: int
    ino: int
    pending: str = ""


_offsets: dict[str, _TailState] = {}


class LogError(Exception):
    pass


# ------------------------------------------------------------------ 旧的手工登记接口（保留兼容）
def page(conn: Connection, curr: int, limit: int) -> dict:
    total = conn.execute(select(func.count()).select_from(T.log)).scalar_one()
    stmt = select(T.log).order_by(T.log.c.id.desc()).limit(limit).offset((curr - 1) * limit)
    rows = [dict(row) for row in conn.execute(stmt).mappings()]
    return {
        "count": total,
        "curr": curr,
        "limit": limit,
        "records": [row_to_json("log", row) for row in rows],
    }


def save(conn: Connection, log: dict) -> str:
    data = {key: value for key, value in log.items() if key in T.log.c.keys()}
    path = str(data.get("path") or "")
    if not path or Path(path).is_dir():
        raise LogError("路径非文件")
    existing = conn.execute(select(func.count()).select_from(T.log).where(T.log.c.path == path)).scalar_one()
    if existing and not data.get("id"):
        raise LogError("该路径已存在")
    return dbops.insert_or_update(conn, T.log, data)


def detail(conn: Connection, id_: str) -> dict | None:
    row = Repo(conn).by_id(T.log, id_)
    return row_to_json("log", row) if row is not None else None


def delete(conn: Connection, id_: str) -> None:
    dbops.delete_by_id(conn, T.log, id_)


# ------------------------------------------------------------------ nginx logs 目录
def nginx_dir(conn: Connection) -> Path | None:
    repo = Repo(conn)
    raw_dir = str(repo.setting("nginxDir") or "").strip()
    if raw_dir:
        return Path(raw_dir)
    raw_exe = str(repo.setting("nginxExe") or "").strip()
    if raw_exe:
        return Path(raw_exe).parent
    raw_conf = str(repo.setting("nginxPath") or "").strip()
    if raw_conf:
        return Path(raw_conf).parent.parent
    return None


LOG_DIR_KEY = "logDir"


def auto_logs_dir(conn: Connection) -> Path | None:
    base = nginx_dir(conn)
    return base / "logs" if base is not None else None


def custom_logs_dir(conn: Connection) -> str:
    return str(settings_service.get(conn, LOG_DIR_KEY) or "").strip()


def logs_dir(conn: Connection) -> Path | None:
    """日志目录：优先用用户自定义的目录，未设置时自动解析 nginxDir/logs。"""
    custom = custom_logs_dir(conn)
    if custom:
        return Path(custom)
    return auto_logs_dir(conn)


def set_logs_dir(conn: Connection, directory: str) -> None:
    """设置自定义日志目录；传空串则清除自定义，恢复自动解析。"""
    value = str(directory or "").strip()
    if not value:
        settings_service.remove(conn, LOG_DIR_KEY)
        return
    local = host_env.local_path(Path(value))
    if not local.is_dir():
        raise LogError(f"日志目录不存在：{value}")
    settings_service.set_value(conn, LOG_DIR_KEY, value)


def _kind(name: str) -> str:
    lower = name.lower()
    if "error" in lower:
        return "error"
    if "access" in lower:
        return "access"
    return "other"


def _is_rotated(name: str) -> bool:
    """只有以 ``.log`` 结尾的才是当前正在写的日志；``access.log.1`` / ``.log.2.gz`` 属于轮转文件。"""
    lower = name.lower()
    idx = lower.rfind(".log")
    return idx < 0 or idx != len(lower) - 4


def _first_port(listen: object) -> str:
    text = str(listen or "").strip()
    if not text:
        return ""
    first = text.split(",")[0].strip()
    match = re.search(r"(\d+)$", first)
    return match.group(1) if match else ""


def _log_basename(text: str, port: str) -> str:
    """按配置生成的规则（加端口前缀）取日志文件名；off / syslog 等没有文件则返回空串。"""
    value = _log_with_port(text, port).strip()
    if not value:
        return ""
    first = value.split()[0].replace("\\", "/")
    if first in {"off", "stderr", "stdout"} or first.startswith("syslog:"):
        return ""
    return first.rsplit("/", 1)[-1]


def _log_sources(conn: Connection) -> dict[str, list[str]]:
    """日志文件名 -> 来源描述（正向代理 3128 / 四层代理 TCP 9000），供页面区分多条访问日志。"""
    owners: dict[str, list[str]] = {}

    def add(name: str, owner: str) -> None:
        if not name:
            return
        bucket = owners.setdefault(name, [])
        if owner not in bucket:
            bucket.append(owner)

    for row in conn.execute(select(T.forward)).mappings():
        port = _first_port(row.get("listen"))
        if not port:
            continue
        owner = f"正向代理 {port}"
        access = str(row.get("access_log") or "").strip() or FORWARD_DEFAULT_ACCESS_LOG
        error = str(row.get("error_log") or "").strip() or FORWARD_DEFAULT_ERROR_LOG
        add(_log_basename(access, port), owner)
        add(_log_basename(error, port), owner)

    for row in conn.execute(select(T.server)).mappings():
        try:
            proxy_type = int(str(row.get("proxy_type") or 0))
        except ValueError:
            proxy_type = 0
        if proxy_type not in (1, 2):
            continue
        port = _first_port(row.get("listen"))
        if not port:
            continue
        protocol = "udp" if proxy_type == 2 else "tcp"
        owner = f"四层代理 {protocol.upper()} {port}"
        access = str(row.get("access_log") or "").strip() or STREAM_DEFAULT_ACCESS_LOG.format(protocol=protocol)
        error = str(row.get("error_log") or "").strip() or STREAM_DEFAULT_ERROR_LOG.format(protocol=protocol)
        add(_log_basename(access, port), owner)
        add(_log_basename(error, port), owner)

    return owners


def list_files(conn: Connection) -> dict:
    directory = logs_dir(conn)
    auto = auto_logs_dir(conn)
    meta = {
        "dir": str(directory) if directory is not None else "",
        "autoDir": str(auto) if auto is not None else "",
        "custom": bool(custom_logs_dir(conn)),
    }
    if directory is None:
        return {**meta, "files": []}
    local_dir = host_env.local_path(directory)
    if not local_dir.is_dir():
        return {**meta, "files": []}

    sources = _log_sources(conn)
    files = []
    for path in sorted(local_dir.iterdir(), key=lambda item: item.name.lower()):
        if not path.is_file():
            continue
        name = path.name
        if ".log" not in name.lower():
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        files.append(
            {
                "name": name,
                "size": stat.st_size,
                "mtime": int(stat.st_mtime * 1000),
                "kind": _kind(name),
                "rotated": _is_rotated(name),
                "sources": sources.get(name, []),
            }
        )
    return {**meta, "files": files}


def resolve_file(conn: Connection, name: str) -> Path | None:
    directory = logs_dir(conn)
    if directory is None or not name:
        return None
    local_dir = host_env.local_path(directory)
    try:
        base = local_dir.resolve()
        path = (local_dir / name).resolve()
    except OSError:
        return None
    if path.parent != base or not path.is_file():
        return None
    return path


_ROT_NUMERIC_RE = re.compile(r"\.(\d+)(\.gz)?")
_ROT_DATE_RE = re.compile(r"[-.](\d{4})-?(\d{2})-?(\d{2})(\.gz)?")


def _rotation_archives(current: Path) -> list[Path]:
    """同目录下属于该日志的轮转归档（.1 / .2.gz / -20261201 / .2026-12-01 等），按修改时间从旧到新。"""
    base = current.name
    archives: list[Path] = []
    try:
        siblings = list(current.parent.iterdir())
    except OSError:
        return []
    for path in siblings:
        if not path.is_file() or path.name == base or not path.name.startswith(base):
            continue
        suffix = path.name[len(base):]
        if _ROT_NUMERIC_RE.fullmatch(suffix) or _ROT_DATE_RE.fullmatch(suffix):
            archives.append(path)

    def mtime(path: Path) -> float:
        try:
            return path.stat().st_mtime
        except OSError:
            return 0.0

    archives.sort(key=mtime)
    return archives


def _mtime_ms(path: Path) -> int:
    try:
        return int(path.stat().st_mtime * 1000)
    except OSError:
        return 0


def _safe_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def file_info(conn: Connection, name: str) -> dict | None:
    path = resolve_file(conn, name)
    if path is None:
        return None
    stat = path.stat()
    return {
        "name": path.name,
        "size": stat.st_size,
        "mtime": int(stat.st_mtime * 1000),
        "kind": _kind(path.name),
    }


# ------------------------------------------------------------------ 实时读取
def _decode(raw: bytes) -> str:
    return raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def _read_initial(path: Path) -> tuple[str, int, str]:
    """只返回文件尾部完整行；最后一段半行留作 pending。"""
    try:
        size = path.stat().st_size
        start = max(0, size - MAX_INITIAL_BYTES)
        with path.open("rb") as handle:
            handle.seek(start)
            text = _decode(handle.read())
    except OSError:
        return "", 0, ""

    if start > 0:
        first_newline = text.find("\n")
        text = text[first_newline + 1:] if first_newline >= 0 else ""

    if text.endswith("\n"):
        complete, pending = text, ""
    else:
        last_newline = text.rfind("\n")
        if last_newline >= 0:
            complete, pending = text[: last_newline + 1], text[last_newline + 1:]
        else:
            complete, pending = "", text

    lines = complete.splitlines()[-MAX_LINES:]
    content = ("\n".join(lines) + "\n") if lines else ""
    return content, size, pending


def tail_state(guid: str, path: str | Path) -> dict:
    """返回增量内容和游标；reset 表示文件被截断/替换，前端应重置视图。"""
    file_path = Path(path)
    if not file_path.is_file():
        return {"content": "", "offset": 0, "size": 0, "mtime": 0, "reset": False}

    try:
        stat = file_path.stat()
    except OSError:
        return {"content": "", "offset": 0, "size": 0, "mtime": 0, "reset": False}

    key = str(guid)
    ino = int(getattr(stat, "st_ino", 0) or 0)
    with _lock:
        previous = _offsets.get(key)
        reset = (
            previous is None
            or previous.path != str(file_path)
            or previous.offset > stat.st_size
            or (ino and previous.ino and previous.ino != ino)
        )
        if reset:
            content, offset, pending = _read_initial(file_path)
            if len(_offsets) >= MAX_STATES and key not in _offsets:
                _offsets.pop(next(iter(_offsets)))
            _offsets[key] = _TailState(str(file_path), offset, ino, pending)
            return {
                "content": content,
                "offset": offset,
                "size": stat.st_size,
                "mtime": int(stat.st_mtime * 1000),
                "reset": True,
            }

        if stat.st_size == previous.offset and not previous.pending:
            return {
                "content": "",
                "offset": previous.offset,
                "size": stat.st_size,
                "mtime": int(stat.st_mtime * 1000),
                "reset": False,
            }

        try:
            with file_path.open("rb") as handle:
                handle.seek(previous.offset)
                raw = handle.read(MAX_READ_BYTES)
        except OSError:
            return {
                "content": "",
                "offset": previous.offset,
                "size": stat.st_size,
                "mtime": int(stat.st_mtime * 1000),
                "reset": False,
            }

        text = previous.pending + _decode(raw)
        pending = ""
        if text.endswith("\n"):
            content = text
        else:
            last_newline = text.rfind("\n")
            if last_newline < 0:
                content = ""
                pending = text
            else:
                content = text[: last_newline + 1]
                pending = text[last_newline + 1:]

        previous.offset += len(raw)
        previous.ino = ino
        previous.pending = pending
        return {
            "content": content,
            "offset": previous.offset,
            "size": stat.st_size,
            "mtime": int(stat.st_mtime * 1000),
            "reset": False,
        }


def tail(guid: str, path: str | Path) -> str:
    """兼容旧接口：只返回新增文本。"""
    return str(tail_state(guid, path)["content"])


# ------------------------------------------------------------------ 历史查询
_ACCESS_LINE_RE = re.compile(r'\[([^\]]+)\] "([^"]*)" (\d{3}) (\S+)')
_ERROR_LINE_RE = re.compile(r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}) \[([a-z]+)\]")
_ERROR_LEVELS = {"error", "crit", "alert", "emerg"}


def _to_millis(text: str) -> int | None:
    """日志里的时间：nginx access（含时区）和 error（本地时间）常见格式。"""
    raw = (text or "").strip()
    for fmt in (
        "%d/%b/%Y:%H:%M:%S %z",
        "%d/%b/%Y:%H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
    ):
        try:
            return int(datetime.strptime(raw, fmt).timestamp() * 1000)
        except ValueError:
            continue
    return None


def parse_line(line: str) -> dict | None:
    """把一行 nginx access / error 日志解析成结构化字段；无法识别时返回 None。

    兼容默认 combined 格式，也兼容带额外字段（如 request_time）的自定义格式：
    只提取时间、请求、状态码、字节数等共有部分，不要求整行严格匹配。
    """
    match = _ACCESS_LINE_RE.search(line)
    if match:
        time_text, request, status_text, bytes_text = match.groups()
        fields: dict = {"timeText": time_text, "status": int(status_text)}
        prefix_tokens = line[: match.start()].split()
        if prefix_tokens:
            fields["remoteAddr"] = prefix_tokens[0]
        request_parts = request.split()
        if request_parts:
            fields["method"] = request_parts[0]
        if len(request_parts) > 1:
            fields["path"] = request_parts[1]
        if len(request_parts) > 2:
            fields["protocol"] = request_parts[2]
        if bytes_text.isdigit():
            fields["bytes"] = int(bytes_text)
        rest = line[match.end():]
        quoted = re.findall(r'"([^"]*)"', rest)
        if quoted and quoted[0] and quoted[0] != "-":
            fields["referer"] = quoted[0]
        if len(quoted) > 1 and quoted[1] and quoted[1] != "-":
            fields["userAgent"] = quoted[1]
        unquoted = re.sub(r'"[^"]*"', " ", rest)
        floats = [token for token in unquoted.split() if re.fullmatch(r"\d+\.\d+", token)]
        if floats:
            fields["requestTime"] = float(floats[-1])
        time_ms = _to_millis(time_text)
        if time_ms is not None:
            fields["timeMs"] = time_ms
        return fields

    match = _ERROR_LINE_RE.match(line)
    if match:
        time_text, level = match.groups()
        fields = {"timeText": time_text, "level": level}
        time_ms = _to_millis(time_text)
        if time_ms is not None:
            fields["timeMs"] = time_ms
        return fields
    return None


_TEXT_CACHE: "OrderedDict[tuple[str, int, int], tuple[str, bool]]" = OrderedDict()
_TEXT_CACHE_LOCK = threading.Lock()
_TEXT_CACHE_SIZE = 3


def _read_text(path: Path) -> tuple[str, bool]:
    """读取历史日志；大文件只读最近一段，并标记 truncated。"""
    try:
        size = path.stat().st_size
    except OSError:
        return "", False

    if path.suffix.lower() == ".gz":
        with gzip.open(path, "rb") as handle:
            raw = handle.read(MAX_HISTORY_BYTES)
        return _decode(raw), len(raw) >= MAX_HISTORY_BYTES

    truncated = size > MAX_HISTORY_BYTES
    with path.open("rb") as handle:
        if truncated:
            handle.seek(-MAX_HISTORY_BYTES, 2)
        raw = handle.read()
    text = _decode(raw)
    if truncated:
        first_newline = text.find("\n")
        text = text[first_newline + 1:] if first_newline >= 0 else ""
    return text, truncated


def _read_text_cached(path: Path) -> tuple[str, bool]:
    """重复查询 / 翻页时按 (路径, mtime_ns, size) 复用已解码的文本，最多缓存 3 个文件。"""
    try:
        stat = path.stat()
    except OSError:
        return _read_text(path)
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    with _TEXT_CACHE_LOCK:
        cached = _TEXT_CACHE.get(key)
        if cached is not None:
            _TEXT_CACHE.move_to_end(key)
            return cached
    value = _read_text(path)
    with _TEXT_CACHE_LOCK:
        _TEXT_CACHE[key] = value
        _TEXT_CACHE.move_to_end(key)
        while len(_TEXT_CACHE) > _TEXT_CACHE_SIZE:
            _TEXT_CACHE.popitem(last=False)
    return value


def history(
    conn: Connection,
    name: str,
    keyword: str = "",
    limit: int = 200,
    offset: int = 0,
    status: str = "",
    method: str = "",
    use_regex: int = 0,
    since: int = 0,
    until: int = 0,
) -> dict:
    path = resolve_file(conn, name)
    if path is None:
        raise LogError("日志文件不存在")

    limit = max(1, min(int(limit or 200), 1000))
    offset = max(0, int(offset or 0))

    keyword = (keyword or "").strip()
    pattern = None
    if keyword and int(use_regex or 0):
        try:
            pattern = re.compile(keyword)
        except re.error as exc:
            raise LogError(f"正则表达式不正确：{exc}") from exc

    status_tokens = {token.strip().lower() for token in str(status or "").split(",") if token.strip()}
    method_value = str(method or "").strip().upper()
    since_ms = int(since or 0)
    until_ms = int(until or 0)
    need_fields = bool(status_tokens or method_value or since_ms or until_ms)

    # 按日期筛选时跨轮转归档一起查（旧日志已被轮转走），否则只查当前文件
    span = bool(since_ms or until_ms) and not _is_rotated(path.name)
    if span:
        archives = _rotation_archives(path)
        if since_ms:
            # 归档里的行都早于其轮转时间；轮转时间早于 since 的归档不可能命中
            archives = [item for item in archives if _mtime_ms(item) >= since_ms]
        paths = archives + [path]
    else:
        paths = [path]

    entries: list[tuple[str, int, str]] = []
    truncated = False
    total_lines = 0
    scanned_bytes = 0
    for source in paths:
        text, trunc = _read_text_cached(source)
        truncated = truncated or trunc
        source_lines = text.splitlines()
        total_lines += len(source_lines)
        scanned_bytes += min(_safe_size(source), MAX_HISTORY_BYTES)
        for number, line in enumerate(source_lines, 1):
            entries.append((source.name, number, line))

    matched: list[tuple[str, int, str, dict | None]] = []
    for source_name, index, line in entries:
        if keyword:
            if pattern is not None:
                if not pattern.search(line):
                    continue
            elif keyword.lower() not in line.lower():
                continue
        fields: dict | None = None
        if need_fields:
            fields = parse_line(line)
            if fields is None:
                continue
            if status_tokens and not _status_matches(fields, status_tokens):
                continue
            if method_value and str(fields.get("method") or "").upper() != method_value:
                continue
            time_ms = fields.get("timeMs")
            if since_ms and (not isinstance(time_ms, int) or time_ms < since_ms):
                continue
            if until_ms and (not isinstance(time_ms, int) or time_ms > until_ms):
                continue
        matched.append((source_name, index, line, fields))

    matched_count = len(matched)
    end = matched_count - offset
    start = max(0, end - limit) if end > 0 else 0
    page = matched[start:end] if end > 0 else []
    records = []
    for source_name, number, line, fields in page:
        if fields is None:
            fields = parse_line(line)
        record: dict = {"line": number, "text": line, "file": source_name}
        if fields:
            record["fields"] = fields
        records.append(record)

    stat = path.stat()
    return {
        "file": path.name,
        "size": stat.st_size,
        "mtime": int(stat.st_mtime * 1000),
        "truncated": truncated,
        "scannedBytes": scanned_bytes,
        "totalLines": total_lines,
        "count": len(records),
        "matchedCount": matched_count,
        "offset": offset,
        "hasMore": start > 0,
        "records": records,
        "sources": [item.name for item in paths],
    }


def _status_matches(fields: dict, tokens: set[str]) -> bool:
    status_value = fields.get("status")
    level = str(fields.get("level") or "").lower()
    for token in tokens:
        if token == "error":
            if (isinstance(status_value, int) and status_value >= 400) or level in _ERROR_LEVELS:
                return True
            continue
        if len(token) == 3 and token.endswith("xx") and token[0].isdigit():
            if isinstance(status_value, int) and str(status_value).startswith(token[0]):
                return True
            continue
        if token.isdigit() and status_value == int(token):
            return True
    return False
