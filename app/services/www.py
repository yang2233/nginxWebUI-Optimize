"""静态站点（zip 解压）服务，移植 ``WwwController``。"""

from __future__ import annotations

import os
import posixpath
import re
import shutil
import time
import zipfile
from pathlib import Path, PurePosixPath

from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..jsonutil import to_dict
from ..repo import Repo
from ..serialize import row_to_json
from . import host_env

MSG_SAME_DIR = "路径重复"
MSG_ZIP_UNSAFE = "压缩包内包含非法路径或符号链接"
MSG_ZIP_ERROR = "解压错误，请确认压缩包为 zip 格式"
MSG_NOT_MANAGED = "该目录不是通过上传创建的管理目录，已拒绝清空；请重新上传覆盖"
MSG_TARGET_INVALID = "目标目录不能是根目录"
MSG_TARGET_NOT_EMPTY = "目标目录非空且不是 nginxWebUI 管理目录，已拒绝覆盖"
MSG_OUTSIDE_BASES = (
    "目标目录必须位于服务数据目录（www）或 nginx 的 html 目录内；"
    "历史站点请在重新上传时选择新的合规目录"
)
MSG_BASE_ROOT = "不能直接使用基础目录本身，请填写子目录名，避免覆盖已有默认文件"
MSG_DIR_IMMUTABLE = "站点创建后不能修改目标目录"
MSG_SUBDIR_FORMAT = "目录名称只能包含字母、数字、点、下划线和连字符，且须以字母或数字开头"
SUBDIR_MAX = 64
SUBDIR_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
MANAGED_MARKER = ".nginxwebui-www"
MAX_ENTRIES = 5000
MAX_UNCOMPRESSED = 512 * 1024 * 1024
MAX_BACKUPS = 10
BACKUP_DIR_NAME = "www-backup"


class WwwError(Exception):
    pass


def _storage_dir(value, settings=None) -> str:  # noqa: ANN001
    """站点目录的存储 / 展示形式：宿主机直连模式下使用宿主机可见路径。"""
    text = str(value or "")
    if host_env.enabled(settings):
        return host_env.app_host_path(text, settings)
    return text


def _local_dir(value, settings=None) -> Path:  # noqa: ANN001
    """把站点目录（容器路径或宿主机路径）转为本地可读写的路径。"""
    text = str(value or "")
    if host_env.enabled(settings):
        return host_env.app_local_path(text, settings)
    return Path(text)


def allowed_bases(settings, conn: Connection) -> list[dict]:  # noqa: ANN001
    """目标目录白名单：服务数据目录/www + nginx 安装目录/html。

    nginxDir 未配置时不提供 nginx html 选项；宿主机直连模式下返回宿主机可见路径。
    """
    from . import settings as settings_service

    bases = [
        {
            "key": "data",
            "label": "服务数据目录",
            "dir": _storage_dir(str(settings.www_dir), settings),
        }
    ]
    nginx_dir = str(settings_service.get(conn, "nginxDir") or "").strip()
    if nginx_dir:
        local = host_env.local_path(host_env.normalize_host_path(nginx_dir) or nginx_dir)
        bases.append(
            {
                "key": "nginx",
                "label": "nginx html 目录",
                "dir": _storage_dir(str(local / "html"), settings),
            }
        )
    return bases


def _local_bases(settings, conn: Connection) -> list[dict]:  # noqa: ANN001
    return [
        {
            "key": base["key"],
            "label": base["label"],
            "dir": str(_local_dir(base["dir"], settings)),
        }
        for base in allowed_bases(settings, conn)
    ]


def _validate_within_bases(target: Path, bases: list[dict]) -> None:
    resolved = target.expanduser().resolve()
    for base in bases:
        root = Path(str(base["dir"])).resolve()
        if resolved == root:
            raise WwwError(MSG_BASE_ROOT)
        if resolved.is_relative_to(root):
            return
    raise WwwError(MSG_OUTSIDE_BASES)


def _validate_subdir_text(name: str) -> None:
    if not name:
        raise WwwError("请填写目录名称")
    if len(name) > SUBDIR_MAX:
        raise WwwError(f"目录名称不能超过 {SUBDIR_MAX} 个字符")
    if not SUBDIR_PATTERN.match(name):
        raise WwwError(MSG_SUBDIR_FORMAT)
    if name.endswith("."):
        raise WwwError("目录名称不能以点结尾")
    if name.split(".")[0].upper() in _WINDOWS_RESERVED:
        raise WwwError("目录名称不能使用系统保留名")


def _validate_new_subdir(target: Path, bases: list[dict]) -> None:
    """新建站点时校验子目录名：只允许一级子目录，格式与长度受限。"""
    resolved = target.expanduser().resolve()
    for base in bases:
        root = Path(str(base["dir"])).resolve()
        if resolved.is_relative_to(root) and resolved != root:
            rel = resolved.relative_to(root)
            if len(rel.parts) != 1:
                raise WwwError("目录名称只能是一级名称，不能包含路径分隔符")
            _validate_subdir_text(rel.parts[0])
            return


def _canonical_dir(value, settings=None) -> str:  # noqa: ANN001
    """规范化目录字符串：折叠 . / ..；宿主模式保留 POSIX 路径，非宿主 Windows 统一为反斜杠。"""
    text = str(value or "").strip()
    if not text:
        return ""
    if host_env.enabled(settings):
        return posixpath.normpath(text.replace("\\", "/"))
    if os.name == "nt":
        text = text.replace("/", "\\")
    return os.path.normpath(text)


def _dir_key(value, settings=None) -> str:  # noqa: ANN001
    """查重用的规范键：Windows 下忽略大小写（NTFS 大小写不敏感）。"""
    return os.path.normcase(_canonical_dir(value, settings))


def list_all(conn: Connection, settings=None) -> list[dict]:  # noqa: ANN001
    items = []
    for row in Repo(conn).all(T.www, order_by="dir"):
        item = row_to_json("www", row)
        item["packageStatus"] = _package_status(row.get("dir") or "", settings)
        items.append(item)
    return items


def _package_status(dir_: str, settings=None) -> str:  # noqa: ANN001
    """站点包状态：uploaded 已上传 / empty 已清空 / none 未上传（目录不存在或不是管理目录）。"""
    if not dir_:
        return "none"
    target = _local_dir(dir_, settings)
    try:
        if not target.is_dir() or not (target / MANAGED_MARKER).is_file():
            return "none"
        for child in target.iterdir():
            if child.name != MANAGED_MARKER:
                return "uploaded"
        return "empty"
    except OSError:
        return "none"


def normalize_dirs(conn: Connection, settings=None) -> int:  # noqa: ANN001
    """启动时一次性修正：规范化历史目录（分隔符混用），并合并同一目录的重复记录。

    重复时保留最近更新的那条，其余记录删除（连带清理它们的备份目录）。
    返回删除的重复记录数。
    """
    rows = Repo(conn).all(T.www)
    for row in rows:
        normalized = _canonical_dir(row.get("dir") or "", settings)
        if normalized and normalized != row.get("dir"):
            conn.execute(
                T.www.update().where(T.www.c.id == row["id"]).values(dir=normalized)
            )
            row["dir"] = normalized

    groups: dict[str, list[dict]] = {}
    for row in rows:
        key = _dir_key(row.get("dir") or "", settings)
        if key:
            groups.setdefault(key, []).append(row)

    removed = 0
    for items in groups.values():
        if len(items) < 2:
            continue
        items.sort(key=lambda r: (str(r.get("update_time") or ""), str(r.get("id") or "")))
        for row in items[:-1]:
            dbops.delete_by_id(conn, T.www, row["id"])
            removed += 1
            if settings is not None and re.fullmatch(r"[A-Za-z0-9_-]+", str(row["id"] or "")):
                shutil.rmtree(_backup_root(settings) / str(row["id"]), ignore_errors=True)
    return removed


def _entry_name(info: zipfile.ZipInfo) -> str:
    """Windows 打的 zip 常用 GBK 文件名，且不会置 UTF-8 标志位。"""
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("gbk")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return info.filename


def _safe_destination(target_root: Path, name: str) -> Path:
    normalized = name.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if pure.is_absolute() or ".." in pure.parts:
        raise WwwError(MSG_ZIP_UNSAFE)
    destination = (target_root / normalized).resolve()
    if not destination.is_relative_to(target_root):
        raise WwwError(MSG_ZIP_UNSAFE)
    return destination


def _extract_safely(zip_path: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    target_root = target.resolve()

    with zipfile.ZipFile(zip_path) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise WwwError(f"压缩包文件数超过 {MAX_ENTRIES}，已拒绝解压")
        total_size = sum(max(0, info.file_size) for info in infos)
        if total_size > MAX_UNCOMPRESSED:
            raise WwwError(f"压缩包解压后超过 {MAX_UNCOMPRESSED // 1024 // 1024} MB，已拒绝解压")

        for info in infos:
            name = _entry_name(info)
            if info.flag_bits & 0x1:
                raise WwwError("不支持加密的 zip 压缩包")
            # 符号链接在外部属性里，解压时可能跳出目标目录
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise WwwError(MSG_ZIP_UNSAFE)
            _safe_destination(target_root, name)

        for info in infos:
            name = _entry_name(info)
            destination = _safe_destination(target_root, name)
            if info.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, destination.open("wb") as output:
                shutil.copyfileobj(source, output, length=1024 * 1024)

    (target_root / MANAGED_MARKER).write_text("managed by nginxWebUI\n", encoding="utf-8")


def _validate_target(path: Path) -> None:
    resolved = path.expanduser().resolve()
    if resolved.parent == resolved:
        raise WwwError(MSG_TARGET_INVALID)
    if resolved.exists():
        if not resolved.is_dir():
            raise WwwError("目标路径已存在且不是目录")
        entries = list(resolved.iterdir())
        if entries and not (resolved / MANAGED_MARKER).is_file():
            raise WwwError(MSG_TARGET_NOT_EMPTY)


def add_over(conn: Connection, www: dict, settings) -> str:  # noqa: ANN001
    data = to_dict(www)
    dir_ = _canonical_dir(data.get("dir") or "", settings)
    if dir_:
        dir_ = _storage_dir(dir_, settings)
    dir_temp = str(data.get("dir_temp") or "")
    if not dir_:
        raise WwwError("目标目录为空")

    self_id = str(data.get("id") or "")
    existing = Repo(conn).by_id(T.www, self_id) if self_id else None

    if existing is not None:
        # 站点创建后目录不可修改：只接受与创建时一致的目录
        existing_dir = _storage_dir(_canonical_dir(existing.get("dir") or "", settings), settings)
        if _dir_key(existing_dir, settings) != _dir_key(dir_, settings):
            raise WwwError(MSG_DIR_IMMUTABLE)
        data["dir"] = existing_dir
        dir_ = data["dir"]
    else:
        # 新建：白名单 + 子目录名格式/长度校验（只允许一级子目录）
        bases = _local_bases(settings, conn)
        target_local = _local_dir(dir_, settings)
        _validate_within_bases(target_local, bases)
        _validate_new_subdir(target_local, bases)

    # 查重按规范键（分隔符 / 大小写 / . / .. 归一），避免同一目录换种写法入库两次
    key = _dir_key(dir_, settings)
    for row in Repo(conn).all(T.www):
        if self_id and str(row.get("id")) == self_id:
            continue
        row_dir = _storage_dir(_canonical_dir(row.get("dir") or "", settings), settings)
        if _dir_key(row_dir, settings) == key:
            raise WwwError(MSG_SAME_DIR)
    data["dir"] = dir_

    if dir_temp:
        target = _local_dir(dir_, settings)
        try:
            _validate_target(target)
        except OSError as exc:
            raise WwwError(f"无法读取目标目录：{exc}") from exc
        zip_path = Path(dir_temp)
        if not zip_path.is_file():
            raise WwwError(MSG_ZIP_ERROR)
        # 上传 = 干净重传：已有内容先自动快照，再清空旧文件，最后解压新包
        if existing is not None and _package_status(dir_, settings) == "uploaded":
            create_backup(settings, conn, self_id)
        if target.is_dir() and (target / MANAGED_MARKER).is_file():
            try:
                _clear_contents(target)
            except OSError as exc:
                raise WwwError(f"上传失败（无法清理旧文件）：{exc}") from exc
        try:
            _extract_safely(zip_path, target)
        except zipfile.BadZipFile as exc:
            raise WwwError(MSG_ZIP_ERROR) from exc
        except OSError as exc:
            # 权限不足 / 文件被占用等系统错误：转成业务错误，避免 500 泄漏
            raise WwwError(f"解压失败（目标目录不可写或文件被占用）：{exc}") from exc
        zip_path.unlink(missing_ok=True)

    data.pop("dir_temp", None)
    return dbops.insert_or_update(conn, T.www, data)


def _clear_contents(target: Path) -> None:
    """清空管理目录内的全部文件（保留管理标记）；删除失败向上抛出，不静默半删。"""
    if not target.is_dir():
        return
    if not (target / MANAGED_MARKER).is_file():
        raise WwwError(MSG_NOT_MANAGED)
    for child in target.iterdir():
        if child.name == MANAGED_MARKER:
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink(missing_ok=True)


def detail(conn: Connection, id_: str) -> dict | None:
    row = Repo(conn).by_id(T.www, id_)
    return row_to_json("www", row) if row is not None else None


def _remove_site_dir(target: Path, *, keep_root: bool = False) -> None:
    """删除站点目录；只处理本站上传创建的管理目录（带标记），其它目录不动。"""
    if not target.is_dir():
        return
    if not (target / MANAGED_MARKER).is_file():
        return
    if keep_root:
        _clear_contents(target)
        return
    shutil.rmtree(target)


def delete(conn: Connection, id_: str, settings=None) -> None:  # noqa: ANN001
    """删除站点：先删目录文件（仅管理目录），再删记录，最后删备份。"""
    ids = [part for part in str(id_ or "").split(",") if part]
    base_roots: list[Path] = []
    if settings is not None:
        base_roots = [Path(str(item["dir"])).resolve() for item in _local_bases(settings, conn)]
    for single in ids:
        row = Repo(conn).by_id(T.www, single)
        if row is None or not row.get("dir"):
            continue
        target = _local_dir(str(row["dir"]), settings)
        try:
            # 历史数据可能直接指向基础目录本身：只清内容，不删根目录
            _remove_site_dir(target, keep_root=target.resolve() in base_roots)
        except OSError as exc:
            raise WwwError(f"删除站点目录失败：{exc}") from exc
    dbops.delete_by_id(conn, T.www, id_)
    # 站点记录删除时连带清理其备份（目录名即站点 id，先做合法性校验）
    if settings is not None:
        for single in ids:
            if re.fullmatch(r"[A-Za-z0-9_-]+", single):
                shutil.rmtree(_backup_root(settings) / single, ignore_errors=True)


# ---------------------------------------------------------------- 备份 / 恢复
def _backup_root(settings) -> Path:  # noqa: ANN001
    return settings.home / BACKUP_DIR_NAME


def _site_backup_dir(settings, id_: str) -> Path:  # noqa: ANN001
    if not re.fullmatch(r"[A-Za-z0-9_-]+", str(id_ or "")):
        raise WwwError("站点 ID 不合法")
    return _backup_root(settings) / str(id_)


def _backup_file(settings, id_: str, name: str) -> Path:  # noqa: ANN001
    text = str(name or "")
    clean = Path(text).name
    if not clean or clean != text or not clean.endswith(".zip"):
        raise WwwError("备份文件名不合法")
    path = _site_backup_dir(settings, id_) / clean
    if not path.is_file():
        raise WwwError("备份不存在")
    return path


def _backup_key(path: Path) -> tuple[str, int]:
    """按文件名里的 时间戳-序号 排序（固定宽度时间戳字典序即时间序）。

    不用 mtime：同一秒内连续创建的多份备份 mtime 可能相同，无法区分先后。
    """
    parts = path.stem.split("-")
    stamp = "-".join(parts[:2])
    try:
        seq = int(parts[2]) if len(parts) > 2 else 0
    except ValueError:
        seq = 0
    return (stamp, seq)


def create_backup(settings, conn: Connection, id_: str) -> dict:  # noqa: ANN001
    """把站点目录打成 zip 快照（跳过管理标记与符号链接）。"""
    row = Repo(conn).by_id(T.www, id_)
    if row is None or not row.get("dir"):
        raise WwwError("站点不存在")
    target = _local_dir(str(row["dir"]), settings)
    if not target.is_dir():
        raise WwwError("站点目录不存在，无法备份")

    files: list[Path] = []
    total = 0
    for path in sorted(target.rglob("*")):
        if path.is_symlink():
            raise WwwError(MSG_ZIP_UNSAFE)
        if not path.is_file() or path.name == MANAGED_MARKER:
            continue
        total += path.stat().st_size
        if total > MAX_UNCOMPRESSED:
            raise WwwError(f"站点超过 {MAX_UNCOMPRESSED // 1024 // 1024} MB，无法备份")
        files.append(path)
    if len(files) > MAX_ENTRIES:
        raise WwwError(f"站点文件数超过 {MAX_ENTRIES}，无法备份")

    directory = _site_backup_dir(settings, id_)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    # 序号取同时间戳已有最大值 + 1：不复用被清理的旧名字，保证名字序 = 创建序
    seq = -1
    for item in directory.glob("*.zip"):
        key = _backup_key(item)
        if key[0] == stamp:
            seq = max(seq, key[1])
    name = f"{stamp}.zip" if seq < 0 else f"{stamp}-{seq + 1}.zip"
    dest = directory / name
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(target).as_posix())
    # 最多保留 MAX_BACKUPS 份备份，超出按时间删除最旧的
    existing = sorted(directory.glob("*.zip"), key=_backup_key)
    for old in existing[:-MAX_BACKUPS]:
        old.unlink(missing_ok=True)
    stat = dest.stat()
    return {"name": name, "time": int(stat.st_mtime * 1000), "size": stat.st_size}


def list_backups(settings, conn: Connection, id_: str) -> list[dict]:  # noqa: ANN001
    directory = _site_backup_dir(settings, id_)
    if not directory.is_dir():
        return []
    items = []
    for path in directory.glob("*.zip"):
        stat = path.stat()
        items.append({"name": path.name, "time": int(stat.st_mtime * 1000), "size": stat.st_size})
    return sorted(items, key=lambda item: _backup_key(directory / item["name"]), reverse=True)


def backup_path(settings, conn: Connection, id_: str, name: str) -> Path:  # noqa: ANN001
    return _backup_file(settings, id_, name)


def restore_backup(settings, conn: Connection, id_: str, name: str) -> None:  # noqa: ANN001
    """清空站点目录（须为管理目录）后解压备份，等价一次受控的重传。"""
    path = _backup_file(settings, id_, name)
    row = Repo(conn).by_id(T.www, id_)
    if row is None or not row.get("dir"):
        raise WwwError("站点不存在")
    target = _local_dir(str(row["dir"]), settings)
    _clear_contents(target)
    try:
        _extract_safely(path, target)
    except zipfile.BadZipFile as exc:
        raise WwwError(MSG_ZIP_ERROR) from exc
    except OSError as exc:
        raise WwwError(f"恢复失败（目标目录不可写或文件被占用）：{exc}") from exc


def delete_backup(settings, conn: Connection, id_: str, name: str) -> None:  # noqa: ANN001
    _backup_file(settings, id_, name).unlink(missing_ok=True)
