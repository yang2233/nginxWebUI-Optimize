"""全局参数不预填、init 语义与反向代理实时预览。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, insert, select

from app import tables as T
from app.bootstrap import encode_pass, ensure_admin, ensure_defaults
from app.config import Settings
from app.db import Database
from app.repo import Repo


def _open(tmp_path: Path) -> Database:
    settings = Settings(home=tmp_path / "home")
    settings.ensure_dirs()
    db = Database.from_settings(settings)
    db.init_schema()
    return db


def test_defaults_do_not_seed_global_params(tmp_path: Path) -> None:
    db = _open(tmp_path)
    try:
        with db.connect() as conn:
            conn.execute(
                insert(T.basic).values(id="custom-1", name="worker_processes", value="2", seq="1")
            )
            ensure_defaults(conn)

            basic = {row["name"]: row["value"] for row in conn.execute(select(T.basic)).mappings()}
            http = {row["name"]: row["value"] for row in conn.execute(select(T.http)).mappings()}

            # 已有参数保持不变，且不再自动补基础/HTTP 默认参数
            assert basic["worker_processes"] == "2"
            names = [row["name"] for row in Repo(conn).basic_list()]
            assert names == ["worker_processes"]
            assert http == {}

            # 系统设置仍会补齐
            settings = {
                row["key"]: row["value"]
                for row in conn.execute(select(T.setting)).mappings()
                if row["key"] in {"denyAllow", "denyAllowStream"}
            }
            assert settings == {"denyAllow": "0", "denyAllowStream": "0"}

        # 用户把参数全删掉后，重启也不会自动塞回默认参数
        with db.connect() as conn:
            conn.execute(delete(T.basic))
            conn.execute(delete(T.http))
            ensure_defaults(conn)
            assert conn.execute(select(func.count()).select_from(T.basic)).scalar_one() == 0
            assert conn.execute(select(func.count()).select_from(T.http)).scalar_one() == 0
    finally:
        db.close()


def test_init_admin_never_overwrites(tmp_path: Path) -> None:
    db = _open(tmp_path)
    try:
        with db.connect() as conn:
            assert ensure_admin(conn, "admin", "First123") == "created"

        with db.connect() as conn:
            with pytest.raises(ValueError, match="admin"):
                ensure_admin(conn, "other", "Second123")
            row = conn.execute(select(T.admin)).mappings().one()
            assert row["name"] == "admin"
            assert row["pass"] == encode_pass("First123")

        # 没有 init 参数时保持空库
        empty = _open(tmp_path / "empty")
        try:
            with empty.connect() as conn:
                assert ensure_admin(conn, None, None) == "no_args"
                assert conn.execute(select(func.count()).select_from(T.admin)).scalar_one() == 0
        finally:
            empty.close()
    finally:
        db.close()


def test_settings_resolve_relative_home(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.chdir(tmp_path)
    settings = Settings.load([])
    assert settings.home == (tmp_path / "data").resolve()


def test_first_run_admin_flow(tmp_path: Path) -> None:
    """空库首次打开登录页：只能创建 admin，创建后直接建立会话，之后不能再初始化。"""
    from app.main import create_app

    settings = Settings(home=tmp_path / "first-run")
    settings.ensure_dirs()
    app = create_app(settings)

    with TestClient(app) as client:
        assert client.post("/adminPage/login/getAdminCount").json()["obj"] == 0

        rejected = client.post(
            "/adminPage/login/addAdmin", data={"name": "root", "pass": "Abcd1234"}
        ).json()
        assert rejected["success"] is False
        assert "admin" in rejected["msg"]

        created = client.post(
            "/adminPage/login/addAdmin", data={"name": "admin", "pass": "Abcd1234"}
        ).json()
        assert created["success"] is True
        assert created["obj"]["name"] == "admin"

        who = client.post("/adminPage/login/whoAmI").json()
        assert who["success"] is True
        assert who["obj"]["name"] == "admin"

        again = client.post(
            "/adminPage/login/addAdmin", data={"name": "admin", "pass": "Abcd1234"}
        ).json()
        assert again["success"] is False


def test_create_app_init_does_not_overwrite(tmp_path: Path) -> None:
    from app.main import create_app

    settings = Settings(home=tmp_path / "reuse")
    settings.ensure_dirs()

    with TestClient(create_app(settings, init_admin="admin", init_pass="First123")):
        pass
    with TestClient(create_app(settings, init_admin="admin", init_pass="Second123")):
        pass

    db = Database.from_settings(settings)
    try:
        with db.connect() as conn:
            rows = [dict(row) for row in conn.execute(select(T.admin)).mappings()]
        assert len(rows) == 1
        assert rows[0]["pass"] == encode_pass("First123")
    finally:
        db.close()


def test_server_preview_matches_saved_output(auth_client: TestClient) -> None:
    client = auth_client
    server = {
        "serverName": "preview.a.com",
        "listen": "8088",
        "proxyType": 0,
        "ssl": 0,
        "enable": True,
    }
    locations = [{"path": "/api/", "type": 0, "value": "http://127.0.0.1:9000/"}]
    params = [{"name": "client_max_body_size", "value": "50m", "position": 1}]

    result = client.post(
        "/adminPage/server/preview",
        data={
            "serverJson": json.dumps(server),
            "serverParamJson": json.dumps(params),
            "locationJson": json.dumps(locations),
        },
    ).json()

    assert result["success"] is True
    obj = result["obj"]
    assert obj["decompose"] is False
    assert obj["fileName"] == "nginx.conf"
    conf = obj["conf"]
    assert "server_name preview.a.com" in conf
    assert "listen 8088" in conf
    assert "client_max_body_size 50m" in conf
    assert conf.index("client_max_body_size 50m") < conf.index("server_name preview.a.com")
    assert "location /api/" in conf
    assert "proxy_pass http://127.0.0.1:9000/" in conf


def test_server_preview_includes_ssl_cert(auth_client: TestClient) -> None:
    client = auth_client
    result = client.post(
        "/adminPage/server/preview",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "ssl.a.com",
                    "listen": "8443",
                    "proxyType": 0,
                    "ssl": 1,
                    "http2": 2,
                    "pem": "/data/cert/ssl.a.com/fullchain.pem",
                    "key": "/data/cert/ssl.a.com/key.pem",
                    "protocols": "TLSv1.2 TLSv1.3",
                    "enable": True,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": json.dumps(
                [{"path": "/", "type": 0, "value": "http://127.0.0.1:8080/"}]
            ),
        },
    ).json()

    assert result["success"] is True
    conf = result["obj"]["conf"]
    assert "listen 8443 ssl" in conf
    assert "http2 on" in conf
    assert "ssl_certificate /data/cert/ssl.a.com/fullchain.pem;" in conf
    assert "ssl_certificate_key /data/cert/ssl.a.com/key.pem;" in conf
    assert "ssl_protocols TLSv1.2 TLSv1.3;" in conf
    assert "ssl_session_timeout 5m;" in conf
    assert "ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:" in conf
    assert "ssl_prefer_server_ciphers on;" in conf


def test_server_preview_ssl_ciphers_override(auth_client: TestClient) -> None:
    result = auth_client.post(
        "/adminPage/server/preview",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "ciphers.a.com",
                    "listen": "8443",
                    "proxyType": 0,
                    "ssl": 1,
                    "pem": "/data/cert/ciphers.a.com/fullchain.pem",
                    "key": "/data/cert/ciphers.a.com/key.pem",
                    "protocols": "TLSv1.2 TLSv1.3",
                    "sslCiphers": "ECDHE-RSA-AES128-GCM-SHA256",
                    "enable": True,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": json.dumps(
                [{"path": "/", "type": 0, "value": "http://127.0.0.1:8080/"}]
            ),
        },
    ).json()

    assert result["success"] is True
    conf = result["obj"]["conf"]
    assert "ssl_ciphers ECDHE-RSA-AES128-GCM-SHA256;" in conf


def test_server_preview_https_redirect(auth_client: TestClient) -> None:
    client = auth_client
    result = client.post(
        "/adminPage/server/preview",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "redirect.a.com",
                    "listen": "0.0.0.0:9443,8443",
                    "proxyType": 0,
                    "ssl": 1,
                    "rewrite": 1,
                    "rewriteListen": "80",
                    "pem": "/data/cert/redirect.a.com/fullchain.pem",
                    "key": "/data/cert/redirect.a.com/key.pem",
                    "protocols": "TLSv1.2 TLSv1.3",
                    "enable": True,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": json.dumps(
                [{"path": "/", "type": 0, "value": "http://127.0.0.1:8080/"}]
            ),
        },
    ).json()

    assert result["success"] is True
    conf = result["obj"]["conf"]
    assert "listen 80;" in conf
    # 多端口时跳转地址取第一个 SSL 端口，不能生成 :9443,8443
    assert "return 301 https://$host:9443$request_uri;" in conf
    assert ":9443,8443" not in conf
    # HTTP 跳转必须是独立 server，不能塞进 HTTPS server 的 if
    assert conf.count("server {") == 2
    assert "if ($scheme = http)" not in conf


def test_server_preview_shared_http_ports(auth_client: TestClient) -> None:
    result = auth_client.post(
        "/adminPage/server/preview",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "shared.a.com",
                    "listen": "443,8443",
                    "proxyType": 0,
                    "ssl": 1,
                    "rewrite": 1,
                    "rewriteListen": "80,8080",
                    "httpShare": 1,
                    "ipv6": 1,
                    "http2": 2,
                    "pem": "/data/cert/shared.a.com/fullchain.pem",
                    "key": "/data/cert/shared.a.com/key.pem",
                    "protocols": "TLSv1.2 TLSv1.3",
                    "enable": True,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": json.dumps(
                [{"path": "/", "type": 0, "value": "http://127.0.0.1:8080/"}]
            ),
        },
    ).json()

    assert result["success"] is True
    conf = result["obj"]["conf"]
    assert conf.count("server {") == 1
    for line in [
        "listen 443 ssl;",
        "listen 8443 ssl;",
        "listen [::]:443 ssl;",
        "listen [::]:8443 ssl;",
        "listen 80;",
        "listen 8080;",
        "listen [::]:80;",
        "listen [::]:8080;",
        "http2 on;",
    ]:
        assert line in conf
    assert "if ($scheme = http)" in conf
    assert "return 301 https://$host$request_uri;" in conf


def test_server_preview_shared_http_without_redirect(auth_client: TestClient) -> None:
    result = auth_client.post(
        "/adminPage/server/preview",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "plain.a.com",
                    "listen": "443",
                    "proxyType": 0,
                    "ssl": 1,
                    "rewrite": 0,
                    "rewriteListen": "80",
                    "httpShare": 1,
                    "pem": "/data/cert/plain.a.com/fullchain.pem",
                    "key": "/data/cert/plain.a.com/key.pem",
                    "protocols": "TLSv1.2 TLSv1.3",
                    "enable": True,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": json.dumps(
                [{"path": "/", "type": 0, "value": "http://127.0.0.1:8080/"}]
            ),
        },
    ).json()

    assert result["success"] is True
    conf = result["obj"]["conf"]
    assert conf.count("server {") == 1
    assert "listen 443 ssl;" in conf
    assert "listen 80;" in conf
    assert "if ($scheme = http)" not in conf
    assert "return 301" not in conf


def test_server_preview_https_redirect_443(auth_client: TestClient) -> None:
    result = auth_client.post(
        "/adminPage/server/preview",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "redirect443.a.com",
                    "listen": "0.0.0.0:443",
                    "proxyType": 0,
                    "ssl": 1,
                    "rewrite": 1,
                    "rewriteListen": "80,8080",
                    "pem": "/data/cert/redirect443.a.com/fullchain.pem",
                    "key": "/data/cert/redirect443.a.com/key.pem",
                    "protocols": "TLSv1.2 TLSv1.3",
                    "enable": True,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": json.dumps(
                [{"path": "/", "type": 0, "value": "http://127.0.0.1:8080/"}]
            ),
        },
    ).json()

    assert result["success"] is True
    conf = result["obj"]["conf"]
    assert "return 301 https://$host$request_uri;" in conf
    assert ":443$request_uri" not in conf
    assert "listen 80;" in conf
    assert "listen 8080;" in conf
    assert conf.count("server {") == 2


def test_server_preview_skips_empty_param(auth_client: TestClient) -> None:
    result = auth_client.post(
        "/adminPage/server/preview",
        data={
            "serverJson": json.dumps(
                {"serverName": "empty-param.a.com", "listen": "8080", "proxyType": 0, "enable": True}
            ),
            "serverParamJson": json.dumps([{"name": "", "value": "", "position": 0}]),
            "locationJson": json.dumps(
                [{"path": "/", "type": 0, "value": "http://127.0.0.1:8080/"}]
            ),
        },
    ).json()

    assert result["success"] is True
    conf = result["obj"]["conf"]
    assert not any(line.strip() == ";" for line in conf.splitlines())


def test_server_preview_respects_decompose(auth_client: TestClient) -> None:
    client = auth_client
    client.post("/adminPage/conf/decompose", data={"decompose": "true"})
    try:
        result = client.post(
            "/adminPage/server/preview",
            data={
                "serverJson": json.dumps(
                    {"serverName": "split.a.com", "listen": "80", "proxyType": 0, "enable": True}
                ),
                "serverParamJson": "[]",
                "locationJson": json.dumps(
                    [{"path": "/", "type": 0, "value": "http://127.0.0.1:8080/"}]
                ),
            },
        ).json()
        assert result["success"] is True
        obj = result["obj"]
        assert obj["decompose"] is True
        assert obj["fileName"] == "split.a.com.conf"
        assert obj["include"] == "conf.d/split.a.com.conf"
        assert "include conf.d/split.a.com.conf;" in obj["main"]
    finally:
        client.post("/adminPage/conf/decompose", data={"decompose": "false"})
