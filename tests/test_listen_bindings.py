"""监听绑定（方案 A）：旧列推导、回写与按绑定生成 listen。"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app import listen


def _bindings(*items: tuple[str, str, int]) -> str:
    return json.dumps([{"ip": ip, "port": port, "ssl": ssl} for ip, port, ssl in items])


def test_listen_helpers_roundtrip() -> None:
    legacy = {"listen": "127.0.0.1:443,8443", "ssl": "1", "rewrite_listen": "80", "http_share": "1"}
    derived = listen.bindings_from_legacy(legacy, "http")
    assert derived == [
        {"ip": "127.0.0.1", "port": "443", "ssl": 1},
        {"ip": "127.0.0.1", "port": "8443", "ssl": 1},
        {"ip": "", "port": "80", "ssl": 0},
    ]
    summary = listen.legacy_from_bindings(derived, "http", False, True)
    assert summary["listen"] == "127.0.0.1:443,8443"
    assert summary["ssl"] == "1"
    assert summary["rewrite_listen"] == "80"
    assert summary["http_share"] == "1"


def test_listen_bindings_validation() -> None:
    ok = [{"ip": "", "port": "443", "ssl": 1}, {"ip": "10.0.0.5", "port": "443", "ssl": 1}]
    listen.check_bindings(ok, "http", False, False)  # 不同 IP 的同端口合法

    dup = [{"ip": "", "port": "80", "ssl": 0}, {"ip": "", "port": "80", "ssl": 0}]
    try:
        listen.check_bindings(dup, "http", True, False)
    except ValueError as exc:
        assert "重复" in str(exc)
    else:
        raise AssertionError("重复端口应报错")


def test_server_preview_uses_per_binding_listen(auth_client: TestClient) -> None:
    server = {
        "serverName": "mix.a.com",
        "listen": "443",
        "ssl": 1,
        "rewrite": 0,
        "httpShare": 1,
        "rewriteListen": "80",
        "pem": "/data/cert/mix/fullchain.pem",
        "key": "/data/cert/mix/key.pem",
        "enable": True,
        "listenJson": _bindings(("0.0.0.0", "443", 1), ("0.0.0.0", "80", 0), ("127.0.0.1", "8443", 1)),
    }
    resp = auth_client.post(
        "/adminPage/server/preview",
        data={"serverJson": json.dumps(server), "serverParamJson": "[]", "locationJson": "[]"},
    ).json()
    assert resp["success"] is True, resp
    conf = resp["obj"]["conf"]
    assert "listen 0.0.0.0:443 ssl" in conf
    assert "listen 0.0.0.0:80" in conf
    assert "listen 127.0.0.1:8443 ssl" in conf


def test_server_save_persists_listen_json_and_legacy_summary(auth_client: TestClient) -> None:
    payload = {
        "serverName": "mix-save.a.com",
        "listen": "443",
        "ssl": 1,
        "rewrite": 1,
        "httpShare": 0,
        "rewriteListen": "80",
        "pem": "/data/cert/mix/fullchain.pem",
        "key": "/data/cert/mix/key.pem",
        "enable": True,
        "listenJson": _bindings(("0.0.0.0", "443", 1), ("0.0.0.0", "80", 0)),
    }
    saved = auth_client.post(
        "/adminPage/server/addOver",
        data={"serverJson": json.dumps(payload), "serverParamJson": "[]", "locationJson": "[]"},
    ).json()
    assert saved["success"] is True, saved

    rows = auth_client.post("/api/server/getPage", data={"curr": 1, "limit": 50}).json()["obj"]["records"]
    row = next(item for item in rows if item["serverName"] == "mix-save.a.com")
    detail = auth_client.post("/adminPage/server/detail", data={"id": str(row["id"])}).json()["obj"]["server"]
    assert json.loads(detail["listenJson"]) == [
        {"ip": "0.0.0.0", "port": "443", "ssl": 1},
        {"ip": "0.0.0.0", "port": "80", "ssl": 0},
    ]
    assert detail["listen"] == "0.0.0.0:443"
    assert detail["ssl"] == 1
    assert detail["rewriteListen"] == "0.0.0.0:80"


def test_tcp_preview_uses_per_binding_udp(auth_client: TestClient) -> None:
    """四层代理：listen_json 里逐绑定的 udp 标记决定每条 listen 是否带 udp。"""
    server = {
        "proxyType": 2,
        "listen": "15353",
        "listenJson": json.dumps(
            [
                {"ip": "", "port": "15353", "ssl": 0, "udp": 1},
                {"ip": "", "port": "15354", "ssl": 0, "udp": 0},
            ]
        ),
        "reuseport": True,
        "proxyProtocol": 0,
        "enable": True,
    }
    resp = auth_client.post(
        "/adminPage/server/preview",
        data={"serverJson": json.dumps(server), "serverParamJson": "[]", "locationJson": "[]"},
    ).json()
    assert resp["success"] is True, resp
    conf = resp["obj"]["conf"]
    assert "listen 15353 udp" in conf
    assert "listen 15354;\n" in conf or "listen 15354 " in conf
    assert "listen 15354 udp" not in conf
