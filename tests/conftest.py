"""测试夹具：一个临时数据目录 + 与 Java 版等价的初始化数据。"""

from __future__ import annotations

import base64
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import tables as T  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db import Database  # noqa: E402

GOLDEN_CONF = Path(__file__).resolve().parent / "fixtures" / "conf-basic.conf"

#: InitConfig 里写死的两条基础参数，注意 events 是「带花括号的原始文本」
EVENTS_VALUE = "{\r\n    worker_connections  1024;\r\n    accept_mutex on;\r\n}"


def insert_rows(conn, table, rows: list[dict]) -> None:  # noqa: ANN001
    """逐行插入：SQLAlchemy 的 executemany 要求每行键集合一致。"""
    for row in rows:
        conn.execute(insert(table).values(**row))


def seed_defaults(conn) -> None:  # noqa: ANN001
    """对应 Java 版 InitConfig：基础参数与 http 默认值。"""
    insert_rows(
        conn,
        T.basic,
        [
            {"id": "basic-1", "name": "worker_processes", "value": "auto", "seq": "1"},
            {"id": "basic-2", "name": "events", "value": EVENTS_VALUE, "seq": "2"},
        ],
    )
    insert_rows(
        conn,
        T.http,
        [
            {"id": "http-1", "name": "include", "value": "mime.types", "seq": "0", "enable": "true"},
            {"id": "http-2", "name": "default_type", "value": "application/octet-stream", "seq": "1", "enable": "true"},
        ],
    )


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    home = tmp_path / "home"
    cfg = Settings(home=home)
    cfg.ensure_dirs()
    return cfg


def twice(value: str) -> str:
    """前端对登录参数做了两次 Base64。"""
    return base64.b64encode(base64.b64encode(value.encode("utf-8"))).decode("ascii")


@pytest.fixture()
def client(tmp_path: Path, monkeypatch) -> TestClient:  # noqa: ANN001
    from app.main import create_app

    settings = Settings(home=tmp_path / "home")
    app = create_app(settings, init_admin="admin", init_pass="Admin123456")
    # 验证码固定为 1111，登录用例可以直接提交（仍走 captcha 校验逻辑）
    monkeypatch.setattr("app.captcha.new_code", lambda length=5: "1111")
    return TestClient(app)


@pytest.fixture()
def auth_client(client: TestClient) -> TestClient:
    client.get("/adminPage/login/getCode")
    response = client.post(
        "/adminPage/login/login",
        data={"name": twice("admin"), "pass": twice("Admin123456"), "code": twice("1111")},
    ).json()
    assert response["success"] is True
    return client


@pytest.fixture()
def database(settings: Settings) -> Database:
    db = Database.from_settings(settings)
    db.init_schema()
    # 与 Java 版 InitConfig 对齐：黑白名单开关默认 0
    with db.connect() as conn:
        insert_rows(
            conn,
            T.setting,
            [
                {"id": "set-deny", "key": "denyAllow", "value": "0"},
                {"id": "set-deny-stream", "key": "denyAllowStream", "value": "0"},
            ],
        )
    yield db
    db.close()


@pytest.fixture()
def defaults(database: Database) -> Database:
    """只有 InitConfig 默认数据，还没有任何 server。"""
    with database.connect() as conn:
        seed_defaults(conn)
    return database


@pytest.fixture()
def seeded(defaults: Database) -> Database:
    """再写入 Java 金样本脚本里同样的 server + 2 个 location。"""
    with defaults.connect() as conn:
        insert_rows(
            conn,
            T.server,
            [
                {
                    "id": "srv-golden",
                    "server_name": "golden.a.com www.golden.a.com",
                    "listen": "443",
                    "def": "0",
                    "ipv6": "0",
                    "rewrite": "0",
                    "rewrite_listen": "80",
                    "ssl": "1",
                    "http2": "2",
                    "proxy_protocol": "0",
                    "pem": "/etc/nginx/cert/golden.pem",
                    "key": "/etc/nginx/cert/golden.key",
                    "proxy_type": "0",
                    "enable": "true",
                    "descr": "金样本站点",
                    "protocols": "TLSv1 TLSv1.1 TLSv1.2 TLSv1.3",
                    "seq": None,
                    "deny_allow": "0",
                }
            ],
        )
        insert_rows(
            conn,
            T.location,
            [
                {
                    "id": "1001",
                    "server_id": "srv-golden",
                    "path": "/static/",
                    "type": "1",
                    "return_path": "1",
                    "upstream_type": "http",
                    "root_path": "/var/www/static",
                    "root_page": "index.html",
                    "root_type": "root",
                    "header": "1",
                    "header_host": "$host",
                    "websocket": "0",
                    "cros": "0",
                    "enable": "1",
                },
                {
                    "id": "1002",
                    "server_id": "srv-golden",
                    "path": "/",
                    "type": "0",
                    "return_path": "1",
                    "value": "http://127.0.0.1:8080/",
                    "upstream_type": "http",
                    "header": "1",
                    "header_host": "$host",
                    "websocket": "0",
                    "cros": "0",
                    "enable": "1",
                },
            ],
        )
    return defaults
