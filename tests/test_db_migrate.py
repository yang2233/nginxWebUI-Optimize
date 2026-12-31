"""SQLite -> SQLite 的迁移工具测试（真实 MySQL 联调在外部进行）。"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, select

from app import dbops
from app import tables as T
from app.db import Database
from app.db_migrate import copy_database


def _make_source(path: Path) -> Database:
    database = Database(f"sqlite:///{path.as_posix()}")
    database.init_schema()
    with database.connect() as conn:
        dbops.insert_raw(
            conn,
            T.admin,
            {"id": "admin-1", "name": "测试管理员", "pass": "hash", "type": "0"},
        )
        dbops.insert_raw(
            conn,
            T.setting,
            {"id": "set-key", "key": "nginxPath", "value": "/etc/nginx/nginx.conf"},
        )
        dbops.insert_raw(
            conn,
            T.server,
            {"id": "srv-1", "server_name": "测试.example.com", "listen": "443", "seq": "1"},
        )
        dbops.insert_raw(
            conn,
            T.location,
            {"id": "loc-1", "server_id": "srv-1", "path": "/", "type": "0", "value": "http://127.0.0.1:8080/"},
        )
        dbops.insert_raw(
            conn,
            T.template,
            {"id": "tpl-1", "name": "中文模板", "def": "server"},
        )
        dbops.insert_raw(
            conn,
            T.param,
            {"id": "param-1", "template_id": "tpl-1", "name": "add_header", "value": "中文值"},
        )
    return database


def test_copy_database_preserves_ids_and_chinese(tmp_path: Path) -> None:
    source_path = tmp_path / "source.db"
    target_path = tmp_path / "target.db"
    source = _make_source(source_path)
    source.close()

    source_engine = create_engine(f"sqlite:///{source_path.as_posix()}", future=True)
    target = Database(f"sqlite:///{target_path.as_posix()}")
    try:
        counts = copy_database(source_engine, target, log=lambda _: None)
        assert counts["admin"] == 1
        assert counts["server"] == 1
        assert counts["location"] == 1
        assert counts["template"] == 1
        assert counts["param"] == 1

        with target.connect() as conn:
            admin = conn.execute(select(T.admin).where(T.admin.c.id == "admin-1")).mappings().first()
            assert admin["name"] == "测试管理员"
            server = conn.execute(select(T.server).where(T.server.c.id == "srv-1")).mappings().first()
            assert server["server_name"] == "测试.example.com"
            location = conn.execute(select(T.location).where(T.location.c.id == "loc-1")).mappings().first()
            assert location["server_id"] == "srv-1"
            param = conn.execute(select(T.param).where(T.param.c.id == "param-1")).mappings().first()
            assert param["value"] == "中文值"
            setting = conn.execute(select(T.setting).where(T.setting.c.key == "nginxPath")).mappings().first()
            assert setting["value"] == "/etc/nginx/nginx.conf"
    finally:
        target.close()
        source_engine.dispose()


def test_copy_database_refuses_non_empty_target(tmp_path: Path) -> None:
    source_path = tmp_path / "source.db"
    target_path = tmp_path / "target.db"
    source = _make_source(source_path)
    source.close()

    target = Database(f"sqlite:///{target_path.as_posix()}")
    target.init_schema()
    with target.connect() as conn:
        dbops.insert_raw(conn, T.setting, {"id": "target-set", "key": "keep", "value": "1"})

    source_engine = create_engine(f"sqlite:///{source_path.as_posix()}", future=True)
    try:
        with pytest.raises(RuntimeError, match="--truncate"):
            copy_database(source_engine, target, log=lambda _: None)
        with target.connect() as conn:
            assert conn.execute(select(T.setting).where(T.setting.c.id == "target-set")).first() is not None
    finally:
        target.close()
        source_engine.dispose()


def test_copy_database_truncate_replaces_target(tmp_path: Path) -> None:
    source_path = tmp_path / "source.db"
    target_path = tmp_path / "target.db"
    source = _make_source(source_path)
    source.close()

    target = Database(f"sqlite:///{target_path.as_posix()}")
    target.init_schema()
    with target.connect() as conn:
        dbops.insert_raw(conn, T.setting, {"id": "target-set", "key": "keep", "value": "1"})

    source_engine = create_engine(f"sqlite:///{source_path.as_posix()}", future=True)
    try:
        copy_database(source_engine, target, truncate=True, log=lambda _: None)
        with target.connect() as conn:
            assert conn.execute(select(T.setting).where(T.setting.c.id == "target-set")).first() is None
            assert conn.execute(select(T.setting).where(T.setting.c.key == "nginxPath")).first() is not None
    finally:
        target.close()
        source_engine.dispose()


def test_dry_run_does_not_create_schema_or_write(tmp_path: Path) -> None:
    source_path = tmp_path / "source.db"
    target_path = tmp_path / "target.db"
    source = _make_source(source_path)
    source.close()

    target = Database(f"sqlite:///{target_path.as_posix()}")
    source_engine = create_engine(f"sqlite:///{source_path.as_posix()}", future=True)
    try:
        counts = copy_database(source_engine, target, dry_run=True, log=lambda _: None)
        assert counts["server"] == 1
        assert inspect(target.engine).get_table_names() == []
    finally:
        target.close()
        source_engine.dispose()
