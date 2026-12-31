"""线上 nginx 文件备份。

这里只备份 nginxPath 指向的 nginx.conf 和同级 conf.d/*.conf，
不包含 data/temp 下用于校验的临时文件，也不修改数据库配置。
"""

from __future__ import annotations

import io
import zipfile
from datetime import datetime
from pathlib import Path

from sqlalchemy import Integer, cast, delete as sql_delete, func, select
from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..config import Settings
from ..repo import Repo
from . import host_env
from . import settings as settings_service
from .conf import write_conf_files

KEEP = 30


def _comment(value: str | None) -> str:
    return str(value or "").strip()[:200]


def _online_files(conn: Connection) -> tuple[str, dict[str, str]] | None:
    nginx_path = settings_service.get(conn, "nginxPath")
    if not nginx_path:
        return None
    path = host_env.local_path(host_env.normalize_host_path(nginx_path))
    if not path.is_file():
        return None
    try:
        main = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise OSError("无法读取线上 nginx 配置，已取消上线") from exc

    files: dict[str, str] = {}
    conf_d = path.parent / "conf.d"
    if conf_d.is_dir():
        for item in sorted(conf_d.glob("*.conf")):
            if item.is_file():
                try:
                    files[item.name] = item.read_text(encoding="utf-8", errors="replace")
                except OSError as exc:
                    raise OSError(f"无法读取线上配置 {item.name}，已取消上线") from exc
    return main, files


def create(conn: Connection, settings: Settings, descr: str | None = None) -> str | None:
    """把当前线上 nginx 文件保存为一份备份；没有线上文件时返回 None。"""
    captured = _online_files(conn)
    if captured is None:
        return None
    main, files = captured
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    bak_id = dbops.insert_row(
        conn,
        T.bak,
        {
            "time": stamp,
            "descr": _comment(descr),
            "content": main,
            "data": None,
        },
    )
    for name, content in files.items():
        dbops.insert_row(conn, T.bak_sub, {"bak_id": bak_id, "name": name, "content": content})
    trim(conn)
    return bak_id


def page(conn: Connection, curr: int, limit: int) -> dict:
    trim(conn)
    total = conn.execute(select(func.count()).select_from(T.bak)).scalar_one()
    rows = conn.execute(
        select(
            T.bak.c.id,
            T.bak.c.time,
            T.bak.c.descr,
            T.bak.c.data.is_not(None).label("has_data"),
        )
        .order_by(T.bak.c.time.desc(), cast(T.bak.c.id, Integer).desc())
        .limit(limit)
        .offset((curr - 1) * limit)
    ).mappings().all()
    records = []
    for row in rows:
        file_count = conn.execute(
            select(func.count()).select_from(T.bak_sub).where(T.bak_sub.c.bak_id == row["id"])
        ).scalar_one()
        records.append(
            {
                "id": row["id"],
                "time": row.get("time") or "",
                "descr": row.get("descr") or "",
                "fileCount": int(file_count) + 1,
                "hasData": bool(row.get("has_data")),
            }
        )
    return {"count": total, "curr": curr, "limit": limit, "records": records}


def get(conn: Connection, id_: str) -> tuple[str, dict[str, str]] | None:
    row = Repo(conn).by_id(T.bak, id_)
    if row is None:
        return None
    main = str(row.get("content") or "")
    files: dict[str, str] = {}
    for sub in Repo(conn).where(T.bak_sub, T.bak_sub.c.bak_id == id_):
        raw_name = str(sub.get("name") or "")
        name = Path(raw_name).name
        if name and name == raw_name:
            files[name] = str(sub.get("content") or "")
    return main, files


def download(conn: Connection, id_: str) -> tuple[bytes, str]:
    """把备份打成 zip：nginx.conf + conf.d/*.conf。"""
    row = Repo(conn).by_id(T.bak, id_)
    if row is None:
        raise FileNotFoundError("备份不存在")
    target = get(conn, id_)
    # 移除默认全局参数后，空 nginx.conf 也是合法备份内容，这里只防备份被并发删除
    if target is None:
        raise ValueError("备份内容为空")

    main, files = target
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("nginx.conf", main)
        for name, content in files.items():
            archive.writestr(f"conf.d/{name}", content)

    stamp = str(row.get("time") or "").replace(" ", "_").replace(":", "-")
    filename = f"nginxwebui-nginx-{stamp or id_}.zip"
    return buffer.getvalue(), filename


def restore(conn: Connection, settings: Settings, id_: str) -> dict:
    row = Repo(conn).by_id(T.bak, id_)
    if row is None:
        raise FileNotFoundError("备份不存在")
    target = get(conn, id_)
    # 空配置同样允许恢复（空库/用户删光全局参数时可能出现）
    if target is None:
        raise ValueError("备份内容为空")

    nginx_path = settings_service.get(conn, "nginxPath")
    if not nginx_path:
        raise ValueError("nginxPath 未配置")
    path = host_env.local_path(host_env.normalize_host_path(nginx_path))
    if path.is_dir():
        raise ValueError("nginxPath 指向的是文件夹")

    main, files = target
    names = list(files)
    write_conf_files(settings, str(path), main, [files[name] for name in names], names)
    return {"id": id_}


def delete(conn: Connection, id_: str) -> None:
    ids = [part for part in str(id_).split(",") if part]
    if not ids:
        return
    conn.execute(sql_delete(T.bak_sub).where(T.bak_sub.c.bak_id.in_(ids)))
    conn.execute(sql_delete(T.bak).where(T.bak.c.id.in_(ids)))


def delete_all(conn: Connection) -> None:
    conn.execute(sql_delete(T.bak_sub))
    conn.execute(sql_delete(T.bak))


def trim(conn: Connection, keep: int = KEEP) -> None:
    keep = max(1, int(keep))
    old_ids = list(
        conn.execute(
            select(T.bak.c.id)
            .order_by(T.bak.c.time.desc(), cast(T.bak.c.id, Integer).desc())
            .offset(keep)
        ).scalars()
    )
    if not old_ids:
        return
    conn.execute(sql_delete(T.bak_sub).where(T.bak_sub.c.bak_id.in_(old_ids)))
    conn.execute(sql_delete(T.bak).where(T.bak.c.id.in_(old_ids)))
