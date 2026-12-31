"""远程 MySQL 配置与方言兼容性测试（不依赖真实 MySQL 服务）。"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import mysql, sqlite
from sqlalchemy.engine import URL, make_url
from sqlalchemy.pool import QueuePool
from sqlalchemy.schema import CreateTable

from app import db as db_module
from app import tables as T
from app.config import Settings
from app.db import Database
from app.repo import Repo


def _parsed(value: str | URL) -> URL:
    return value if isinstance(value, URL) else make_url(value)


def test_mysql_url_from_parts(tmp_path: Path) -> None:
    settings = Settings(
        home=tmp_path,
        db_host="db.internal",
        db_port=3307,
        db_name="nginxwebui",
        db_user="webui",
        db_password="p@ss word:/",
    )
    url = _parsed(db_module.make_url(settings))
    assert url.drivername == "mysql+pymysql"
    assert url.host == "db.internal"
    assert url.port == 3307
    assert url.database == "nginxwebui"
    assert url.username == "webui"
    assert url.password == "p@ss word:/"
    assert url.query["charset"] == "utf8mb4"


def test_mysql_url_defaults_driver_and_charset(tmp_path: Path) -> None:
    settings = Settings(home=tmp_path, db_url="mysql://user:pass@db:3306/nginxwebui")
    url = _parsed(db_module.make_url(settings))
    assert url.drivername == "mysql+pymysql"
    assert url.query["charset"] == "utf8mb4"


def test_explicit_url_keeps_other_dialects(tmp_path: Path) -> None:
    settings = Settings(home=tmp_path, db_url=f"sqlite:///{(tmp_path / 'custom.db').as_posix()}")
    assert str(db_module.make_url(settings)).startswith("sqlite:///")


def test_settings_load_mysql_from_cli(tmp_path: Path) -> None:
    settings = Settings.load(
        [
            f"--project.home={tmp_path}",
            "--project.database.host=10.0.0.10",
            "--project.database.port=3307",
            "--project.database.name=nginxwebui",
            "--project.database.username=webui",
            "--project.database.password=secret",
            "--project.database.pool-size=5",
        ]
    )
    assert settings.db_host == "10.0.0.10"
    assert settings.db_port == 3307
    assert settings.db_name == "nginxwebui"
    assert settings.db_user == "webui"
    assert settings.db_password == "secret"
    assert settings.db_pool_size == 5


def test_settings_load_mysql_from_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("NGINXWEBUI_DB_HOST", "db.env")
    monkeypatch.setenv("NGINXWEBUI_DB_NAME", "envdb")
    monkeypatch.setenv("NGINXWEBUI_DB_USER", "envuser")
    monkeypatch.setenv("NGINXWEBUI_DB_PASSWORD", "envpass")
    monkeypatch.setenv("NGINXWEBUI_DB_SSL", "true")
    monkeypatch.setenv("NGINXWEBUI_DB_SSL_CA", "/etc/mysql/ca.pem")
    monkeypatch.setenv("NGINXWEBUI_DB_SSL_VERIFY_CERT", "false")

    settings = Settings.load([f"--project.home={tmp_path}"])
    assert settings.db_host == "db.env"
    assert settings.db_name == "envdb"
    assert settings.db_user == "envuser"
    assert settings.db_password == "envpass"
    assert settings.db_ssl is True
    assert settings.db_ssl_ca == "/etc/mysql/ca.pem"
    assert settings.db_ssl_verify_cert is False


def test_mysql_requires_database_name(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="project.database.name"):
        Settings.load([f"--project.home={tmp_path}", "--project.database.host=db"])


def test_mysql_requires_username(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="project.database.username"):
        Settings.load(
            [
                f"--project.home={tmp_path}",
                "--project.database.host=db",
                "--project.database.name=nginxwebui",
            ]
        )


def test_mysql_ddl_has_quoting_charset_and_longtext() -> None:
    group_ddl = str(CreateTable(T.group).compile(dialect=mysql.dialect()))
    assert "`group`" in group_ddl
    assert "ENGINE=InnoDB" in group_ddl
    assert "CHARSET=utf8mb4" in group_ddl

    setting_ddl = str(CreateTable(T.setting).compile(dialect=mysql.dialect()))
    assert "`key`" in setting_ddl

    remote_ddl = str(CreateTable(T.remote).compile(dialect=mysql.dialect()))
    assert "`select`" in remote_ddl

    bak_ddl = str(CreateTable(T.bak).compile(dialect=mysql.dialect()))
    assert "content LONGTEXT" in bak_ddl
    assert "data LONGTEXT" in bak_ddl

    # SQLite 仍是 TEXT，不引入 MySQL 方言类型
    bak_sqlite = str(CreateTable(T.bak).compile(dialect=sqlite.dialect()))
    assert "LONGTEXT" not in bak_sqlite


@pytest.mark.parametrize("table", list(T.metadata.sorted_tables), ids=lambda table: table.name)
def test_every_table_compiles_on_mysql(table) -> None:  # noqa: ANN001
    ddl = str(CreateTable(table).compile(dialect=mysql.dialect())).strip()
    assert ddl.startswith("CREATE TABLE")
    assert "CHARSET=utf8mb4" in ddl



def test_mysql_ssl_connect_args(tmp_path: Path) -> None:
    settings = Settings(
        home=tmp_path,
        db_ssl=True,
        db_ssl_ca="/etc/mysql/ca.pem",
        db_ssl_verify_cert=False,
    )
    args = db_module._mysql_connect_args(settings)
    assert args["ssl_ca"] == "/etc/mysql/ca.pem"
    assert args["ssl_verify_cert"] is False
    assert args["ssl_verify_identity"] is False
    assert args["connect_timeout"] == 10


def test_mysql_ssl_rejects_identity_without_cert_verify(tmp_path: Path) -> None:
    settings = Settings(
        home=tmp_path,
        db_ssl=True,
        db_ssl_verify_cert=False,
        db_ssl_verify_identity=True,
    )
    with pytest.raises(ValueError, match="主机名校验"):
        db_module._mysql_connect_args(settings)


def test_repo_ordering_compiles_for_mysql() -> None:
    by_seq = select(T.server.c.seq).order_by(Repo._order(T.server, "seq", False))
    assert "CAST(server.seq AS SIGNED INTEGER)" in str(by_seq.compile(dialect=mysql.dialect()))

    by_id = select(T.server.c.id).order_by(Repo._order(T.server, None, False))
    assert "CAST(server.id AS SIGNED INTEGER)" in str(by_id.compile(dialect=mysql.dialect()))
    assert "CAST(server.id AS INTEGER)" in str(by_id.compile(dialect=sqlite.dialect()))


def test_database_engine_uses_mysql_pool_and_hides_password(tmp_path: Path) -> None:
    settings = Settings(
        home=tmp_path,
        db_host="db.internal",
        db_name="nginxwebui",
        db_user="webui",
        db_password="topsecret",
    )
    database = Database.from_settings(settings)
    try:
        assert database.backend == "mysql"
        assert database.engine.dialect.name == "mysql"
        assert isinstance(database.engine.pool, QueuePool)
        assert "topsecret" not in str(database.engine.url)
        assert database.label == "mysql db.internal:3306/nginxwebui"
    finally:
        database.close()
