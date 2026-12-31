"""数据库连接与初始化。

默认使用 ``<home>/sqlite.db``，与 Java 版是同一个文件、同一套 schema。
通过 ``--project.database.url`` 或 ``--project.database.host/name/username/...``
可以切换到远程 MySQL；MySQL 使用 PyMySQL 驱动，默认 utf8mb4。
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import URL, Connection, Engine, make_url as sqlalchemy_make_url
from sqlalchemy.exc import OperationalError

from .config import Settings
from .tables import metadata

MYSQL_DRIVER = "mysql+pymysql"


def _as_url(value: str | URL) -> URL:
    return value if isinstance(value, URL) else sqlalchemy_make_url(value)


def _mysql_url(url: URL, charset: str) -> URL:
    """MySQL URL 的默认驱动与字符集：mysql:// 自动改成 mysql+pymysql。"""
    if url.get_backend_name() != "mysql":
        return url
    if url.drivername == "mysql":
        url = url.set(drivername=MYSQL_DRIVER)
    if "charset" not in url.query:
        url = url.set(query={**url.query, "charset": charset or "utf8mb4"})
    return url


def make_url(settings: Settings) -> str | URL:
    """按配置生成 SQLAlchemy URL；优先级：完整 URL > MySQL 分项 > SQLite。"""
    if settings.db_url:
        url = sqlalchemy_make_url(settings.db_url)
        if url.get_backend_name() == "mysql":
            return _mysql_url(url, settings.db_charset)
        return url

    if settings.db_host:
        return URL.create(
            MYSQL_DRIVER,
            username=settings.db_user,
            password=settings.db_password,
            host=settings.db_host,
            port=settings.db_port,
            database=settings.db_name,
            query={"charset": settings.db_charset},
        )

    return f"sqlite:///{settings.sqlite_path.as_posix()}"


def database_label(value: str | URL) -> str:
    """用于日志的数据库描述，绝不包含密码。"""
    url = _as_url(value)
    if url.get_backend_name() == "sqlite":
        return f"SQLite {url.database}"
    host = url.host or "?"
    port = f":{url.port}" if url.port else ""
    database = url.database or "?"
    return f"{url.get_backend_name()} {host}{port}/{database}"


def _mysql_connect_args(settings: Settings | None) -> dict[str, Any]:
    if settings is None:
        return {"connect_timeout": 10, "read_timeout": 60, "write_timeout": 60}

    args: dict[str, Any] = {
        "connect_timeout": settings.db_connect_timeout,
        "read_timeout": settings.db_read_timeout,
        "write_timeout": settings.db_write_timeout,
    }
    ssl_enabled = settings.db_ssl or any(
        (settings.db_ssl_ca, settings.db_ssl_cert, settings.db_ssl_key)
    )
    if ssl_enabled:
        if settings.db_ssl_verify_identity and not settings.db_ssl_verify_cert:
            raise ValueError("数据库 SSL 配置不能同时开启主机名校验、关闭证书校验")
        if settings.db_ssl_ca:
            args["ssl_ca"] = settings.db_ssl_ca
        if settings.db_ssl_cert:
            args["ssl_cert"] = settings.db_ssl_cert
        if settings.db_ssl_key:
            args["ssl_key"] = settings.db_ssl_key
        args["ssl_verify_cert"] = settings.db_ssl_verify_cert
        args["ssl_verify_identity"] = settings.db_ssl_verify_identity
    return args


class Database:
    def __init__(
        self,
        url: str | URL,
        *,
        echo: bool = False,
        settings: Settings | None = None,
    ):
        target = _as_url(url)
        self.backend = target.get_backend_name()
        kwargs: dict[str, Any] = {}

        if self.backend == "sqlite":
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15}
        elif self.backend == "mysql":
            target = _mysql_url(target, settings.db_charset if settings else "utf8mb4")
            # mysql+pymysql 需要显式安装驱动；给出比 ImportError 更清楚的中文提示
            if target.drivername == MYSQL_DRIVER:
                try:
                    import pymysql  # noqa: F401
                except ImportError as exc:
                    raise RuntimeError(
                        "连接 MySQL 需要 PyMySQL 驱动，请先执行：python -m pip install -r requirements.txt"
                    ) from exc
            kwargs["pool_pre_ping"] = True
            kwargs["pool_size"] = settings.db_pool_size if settings else 10
            kwargs["max_overflow"] = settings.db_max_overflow if settings else 20
            kwargs["pool_timeout"] = settings.db_pool_timeout if settings else 30
            kwargs["pool_recycle"] = settings.db_pool_recycle if settings else 3600
            if target.drivername == MYSQL_DRIVER:
                kwargs["connect_args"] = _mysql_connect_args(settings)

        self.url = target
        self.engine: Engine = create_engine(target, echo=echo, future=True, **kwargs)
        if self.backend == "sqlite":
            # SQLite 默认不等待锁；给一个忙等超时，避免并发请求直接报 database is locked
            @event.listens_for(self.engine, "connect")
            def _set_busy_timeout(dbapi_conn, _record):  # noqa: ANN001
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA busy_timeout=15000")
                # 备份表里存着几 MB 的配置快照，排序时 SQLite 默认会写临时文件；
                # 某些 Windows 环境拿不到可写的临时目录会报 "unable to open database file"。
                # 放到内存里既避开临时目录问题，数据量也完全放得下。
                cur.execute("PRAGMA temp_store=MEMORY")
                cur.close()

    @classmethod
    def from_settings(cls, settings: Settings, *, echo: bool = False) -> "Database":
        return cls(make_url(settings), echo=echo, settings=settings)

    @property
    def label(self) -> str:
        return database_label(self.url)

    def init_schema(self) -> None:
        """建表（已存在则跳过），与 Java 版启动时的自动建表等价。"""
        try:
            metadata.create_all(self.engine)
            self._ensure_columns()
        except OperationalError as exc:
            raise RuntimeError(f"数据库连接或初始化失败（{self.label}）：{getattr(exc, 'orig', exc)}") from exc

    def _ensure_columns(self) -> None:
        """旧库补列，不破坏已有数据。"""
        inspector = inspect(self.engine)
        tables = set(inspector.get_table_names())
        long_text = "LONGTEXT" if self.backend == "mysql" else "TEXT"

        if "server" in tables:
            columns = {column["name"] for column in inspector.get_columns("server")}
            if "ssl_ciphers" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text("ALTER TABLE server ADD COLUMN ssl_ciphers TEXT"))
            if "http_share" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text("ALTER TABLE server ADD COLUMN http_share TEXT"))
            if "reuseport" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text("ALTER TABLE server ADD COLUMN reuseport TEXT"))
            for name in ("access_log", "error_log"):
                if name not in columns:
                    with self.engine.begin() as conn:
                        conn.execute(text(f"ALTER TABLE server ADD COLUMN {name} TEXT"))
            if "listen_json" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE server ADD COLUMN listen_json {long_text}"))

        if "admin" in tables:
            columns = {column["name"] for column in inspector.get_columns("admin")}
            if "descr" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text("ALTER TABLE admin ADD COLUMN descr TEXT"))

        if "bak" in tables:
            columns = {column["name"] for column in inspector.get_columns("bak")}
            if "data" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE bak ADD COLUMN data {long_text}"))
            if "descr" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text("ALTER TABLE bak ADD COLUMN descr TEXT"))

        if "forward" in tables:
            columns = {column["name"] for column in inspector.get_columns("forward")}
            if "forward_param_json" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE forward ADD COLUMN forward_param_json {long_text}"))
            if "location_json" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE forward ADD COLUMN location_json {long_text}"))
            if "server_param_json" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE forward ADD COLUMN server_param_json {long_text}"))
            for name in (
                "resolver_valid",
                "resolver_ipv6_off",
                "resolver_timeout",
                "reuseport",
                "connect_enable",
                "connect_allow",
                "connect_timeout",
                "data_timeout",
                "ssl_server_name",
                "http_version",
                "next_upstream",
                "next_tries",
                "next_timeout",
                "access_log",
                "error_log",
            ):
                if name not in columns:
                    with self.engine.begin() as conn:
                        conn.execute(text(f"ALTER TABLE forward ADD COLUMN {name} TEXT"))
            if "listen_json" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE forward ADD COLUMN listen_json {long_text}"))

        if "deny_allow" in tables:
            columns = {column["name"] for column in inspector.get_columns("deny_allow")}
            if "descr" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text("ALTER TABLE deny_allow ADD COLUMN descr TEXT"))

        if "cert" in tables:
            columns = {column["name"] for column in inspector.get_columns("cert")}
            if "descr" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text("ALTER TABLE cert ADD COLUMN descr TEXT"))
            if "source" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text("ALTER TABLE cert ADD COLUMN source TEXT"))

        for table in ("basic", "stream", "upstream"):
            if table not in tables:
                continue
            columns = {column["name"] for column in inspector.get_columns(table)}
            if "enable" not in columns:
                with self.engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN enable TEXT"))
                    conn.execute(text(f"UPDATE {table} SET enable = 'true' WHERE enable IS NULL"))

    @contextmanager
    def connect(self) -> Iterator[Connection]:
        with self.engine.begin() as conn:
            yield conn

    def close(self) -> None:
        self.engine.dispose()
