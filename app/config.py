"""运行配置：数据目录、数据库地址。

对应 Java 版的 ``--project.home=`` / ``--server.port=`` 启动参数，以及
``app.yml`` 里的 ``project`` 段。
"""

from __future__ import annotations

import os
import secrets
import sys
from dataclasses import dataclass, field
from pathlib import Path


def _parse_args(argv: list[str]) -> dict[str, str]:
    """解析 ``--key=value`` 风格的启动参数。"""
    out: dict[str, str] = {}
    for arg in argv:
        if arg.startswith("--") and "=" in arg:
            key, _, value = arg[2:].partition("=")
            out[key] = value
    return out


def _arg_or_env(args: dict[str, str], key: str, *envs: str, default: str | None = None) -> str | None:
    """命令行优先，其次环境变量；环境变量存在但为空时也视为显式空值。"""
    if key in args:
        return args[key]
    for env in envs:
        if env in os.environ:
            return os.environ[env]
    return default


def _as_int(
    value: str | None,
    default: int,
    *,
    name: str,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    if value is None or str(value).strip() == "":
        return default
    try:
        number = int(str(value).strip())
    except ValueError as exc:
        raise ValueError(f"{name} 必须是整数，当前值：{value!r}") from exc
    if minimum is not None and number < minimum:
        raise ValueError(f"{name} 不能小于 {minimum}，当前值：{number}")
    if maximum is not None and number > maximum:
        raise ValueError(f"{name} 不能大于 {maximum}，当前值：{number}")
    return number


def _as_bool(value: str | None, default: bool, *, name: str) -> bool:
    if value is None or str(value).strip() == "":
        return default
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} 必须是 true/false，当前值：{value!r}")


def _default_static_ui() -> Path:
    return Path(__file__).resolve().parent / "static" / "ui"


@dataclass(slots=True)
class Settings:
    home: Path
    port: int = 8080
    #: 完整 SQLAlchemy URL；优先级高于下面的分项配置
    db_url: str | None = None
    #: MySQL 分项配置（db_url 为空时生效）
    db_host: str | None = None
    db_port: int = 3306
    db_name: str | None = None
    db_user: str | None = None
    #: 不参与 repr，避免调试日志或异常信息里带出数据库密码
    db_password: str | None = field(default=None, repr=False)
    db_charset: str = "utf8mb4"
    db_ssl: bool = False
    db_ssl_ca: str | None = None
    db_ssl_cert: str | None = None
    db_ssl_key: str | None = None
    db_ssl_verify_cert: bool = True
    db_ssl_verify_identity: bool = False
    db_connect_timeout: int = 10
    db_read_timeout: int = 60
    db_write_timeout: int = 60
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_timeout: int = 30
    db_pool_recycle: int = 3600
    debug: bool = False
    #: 仅测试环境：固定验证码（环境变量 NGINXWEBUI_TEST_CAPTCHA），便于 Playwright 登录
    test_captcha: str | None = field(default_factory=lambda: os.environ.get("NGINXWEBUI_TEST_CAPTCHA"))
    #: 仅测试环境：跳过验证码，并让登录页填充测试密码（环境变量 NGINXWEBUI_TEST_MODE）
    test_mode: bool = field(
        default_factory=lambda: os.environ.get("NGINXWEBUI_TEST_MODE", "").strip().lower()
        in {"1", "true", "yes", "on"}
    )
    #: 高权限容器直连宿主机模式：自动发现并管理宿主机 nginx 进程与配置
    host_mode: bool = field(
        default_factory=lambda: os.environ.get("NGINXWEBUI_HOST_MODE", "").strip().lower()
        in {"1", "true", "yes", "on"}
    )
    #: 会话签名密钥（Java 版会话存在内存里，重启即失效，这里同样每次进程随机）
    session_secret: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    #: 静态前端目录（`npm run build` 的产物）
    static_ui: Path = field(default_factory=lambda: _default_static_ui())

    # --- 派生路径 ---------------------------------------------------------
    @property
    def sqlite_path(self) -> Path:
        return self.home / "sqlite.db"

    @property
    def conf_path(self) -> Path:
        return self.home / "nginx.conf"

    @property
    def static_root(self) -> Path:
        """静态资源根目录（ui / doc / favicon.ico / robots.txt 都在下面）。"""
        return self.static_ui.parent

    @property
    def conf_d(self) -> Path:
        return self.home / "conf.d"

    @property
    def cert_dir(self) -> Path:
        return self.home / "cert"

    @property
    def www_dir(self) -> Path:
        return self.home / "www"

    @property
    def log_dir(self) -> Path:
        return self.home / "log"

    @property
    def temp_dir(self) -> Path:
        return self.home / "temp"

    @property
    def acme_dir(self) -> Path:
        return self.home / ".acme.sh"

    def ensure_dirs(self) -> None:
        for path in (self.home, self.conf_d, self.cert_dir, self.www_dir, self.log_dir, self.temp_dir):
            path.mkdir(parents=True, exist_ok=True)

    @classmethod
    def load(
        cls,
        argv: list[str] | None = None,
        *,
        home: str | Path | None = None,
    ) -> "Settings":
        args = _parse_args(list(sys.argv[1:] if argv is None else argv))
        # 默认放当前目录下的 data/，本地直接 `python run.py` 即可；不指定就不会写到系统目录
        raw_home = home or args.get("project.home") or "./data"

        db_url = _arg_or_env(
            args,
            "project.database.url",
            "NGINXWEBUI_DATABASE_URL",
            "NGINXWEBUI_DB_URL",
        )
        db_host = _arg_or_env(args, "project.database.host", "NGINXWEBUI_DB_HOST")
        if db_host is not None:
            db_host = str(db_host).strip() or None

        db_name = _arg_or_env(args, "project.database.name", "NGINXWEBUI_DB_NAME")
        db_user = _arg_or_env(args, "project.database.username", "NGINXWEBUI_DB_USER")
        db_password = _arg_or_env(args, "project.database.password", "NGINXWEBUI_DB_PASSWORD")
        db_charset = _arg_or_env(args, "project.database.charset", "NGINXWEBUI_DB_CHARSET", default="utf8mb4")

        if db_host and not (db_url or "").strip():
            if not (db_name or "").strip():
                raise ValueError("使用远程 MySQL 时必须指定 --project.database.name（或 NGINXWEBUI_DB_NAME）")
            if not (db_user or "").strip():
                raise ValueError("使用远程 MySQL 时必须指定 --project.database.username（或 NGINXWEBUI_DB_USER）")

        settings = cls(
            home=Path(str(raw_home)).expanduser().resolve(),
            port=int(args.get("server.port", "8080")),
            db_url=(db_url or "").strip() or None,
            db_host=db_host,
            db_port=_as_int(
                _arg_or_env(args, "project.database.port", "NGINXWEBUI_DB_PORT"),
                3306,
                name="数据库端口",
                minimum=1,
                maximum=65535,
            ),
            db_name=(db_name or "").strip() or None,
            db_user=(db_user or "").strip() or None,
            db_password=db_password,
            db_charset=(db_charset or "utf8mb4").strip() or "utf8mb4",
            db_ssl=_as_bool(
                _arg_or_env(args, "project.database.ssl", "NGINXWEBUI_DB_SSL"),
                False,
                name="数据库 SSL 开关",
            ),
            db_ssl_ca=_arg_or_env(args, "project.database.ssl-ca", "NGINXWEBUI_DB_SSL_CA") or None,
            db_ssl_cert=_arg_or_env(args, "project.database.ssl-cert", "NGINXWEBUI_DB_SSL_CERT") or None,
            db_ssl_key=_arg_or_env(args, "project.database.ssl-key", "NGINXWEBUI_DB_SSL_KEY") or None,
            db_ssl_verify_cert=_as_bool(
                _arg_or_env(args, "project.database.ssl-verify-cert", "NGINXWEBUI_DB_SSL_VERIFY_CERT"),
                True,
                name="数据库 SSL 证书校验开关",
            ),
            db_ssl_verify_identity=_as_bool(
                _arg_or_env(args, "project.database.ssl-verify-identity", "NGINXWEBUI_DB_SSL_VERIFY_IDENTITY"),
                False,
                name="数据库 SSL 主机名校验开关",
            ),
            db_connect_timeout=_as_int(
                _arg_or_env(args, "project.database.connect-timeout", "NGINXWEBUI_DB_CONNECT_TIMEOUT"),
                10,
                name="数据库连接超时",
                minimum=1,
                maximum=300,
            ),
            db_read_timeout=_as_int(
                _arg_or_env(args, "project.database.read-timeout", "NGINXWEBUI_DB_READ_TIMEOUT"),
                60,
                name="数据库读取超时",
                minimum=1,
                maximum=3600,
            ),
            db_write_timeout=_as_int(
                _arg_or_env(args, "project.database.write-timeout", "NGINXWEBUI_DB_WRITE_TIMEOUT"),
                60,
                name="数据库写入超时",
                minimum=1,
                maximum=3600,
            ),
            db_pool_size=_as_int(
                _arg_or_env(args, "project.database.pool-size", "NGINXWEBUI_DB_POOL_SIZE"),
                10,
                name="数据库连接池大小",
                minimum=1,
                maximum=100,
            ),
            db_max_overflow=_as_int(
                _arg_or_env(args, "project.database.max-overflow", "NGINXWEBUI_DB_MAX_OVERFLOW"),
                20,
                name="数据库连接池溢出数",
                minimum=0,
                maximum=1000,
            ),
            db_pool_timeout=_as_int(
                _arg_or_env(args, "project.database.pool-timeout", "NGINXWEBUI_DB_POOL_TIMEOUT"),
                30,
                name="数据库连接池等待超时",
                minimum=1,
                maximum=300,
            ),
            db_pool_recycle=_as_int(
                _arg_or_env(args, "project.database.pool-recycle", "NGINXWEBUI_DB_POOL_RECYCLE"),
                3600,
                name="数据库连接回收时间",
                minimum=0,
                maximum=86400,
            ),
            debug=args.get("project.debug", "false").lower() in {"1", "true"},
        )
        settings.ensure_dirs()
        return settings
