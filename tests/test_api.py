"""接口层测试：登录、会话、配置生成（不需要真实 nginx）。"""

from __future__ import annotations

import base64
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _twice(value: str) -> str:
    return base64.b64encode(base64.b64encode(value.encode("utf-8"))).decode("ascii")


def _client(tmp_path: Path, monkeypatch) -> TestClient:  # noqa: ANN001
    settings = Settings(home=tmp_path / "home")
    app = create_app(settings, init_admin="admin", init_pass="Admin123456")
    # 固定验证码，方便断言完整登录链路
    monkeypatch.setattr("app.captcha.new_code", lambda length=5: "1111")
    return TestClient(app)


def test_clear_nginx_paths_when_dir_empty(auth_client: TestClient, tmp_path: Path) -> None:
    client = auth_client
    exe = tmp_path / "nginx.exe"
    exe.write_text("", encoding="utf-8")
    conf = tmp_path / "nginx.conf"
    conf.write_text("events {}\n", encoding="utf-8")

    saved = client.post(
        "/adminPage/conf/saveCmd",
        data={"nginxDir": str(tmp_path), "nginxExe": str(exe), "nginxPath": str(conf)},
    ).json()
    assert saved["success"] is True

    cleared = client.post(
        "/adminPage/conf/saveCmd",
        data={"nginxDir": "", "nginxExe": str(exe), "nginxPath": str(conf)},
    ).json()
    assert cleared["success"] is True
    for key in ("nginxDir", "nginxExe", "nginxPath"):
        assert client.post("/adminPage/conf/getKey", data={"key": key}).json()["obj"] == ""


def test_reorder_http_params(auth_client: TestClient) -> None:
    client = auth_client
    first = client.post(
        "/api/basic/insertOrUpdateHttp",
        data={"name": "zz_reorder_a", "value": "1", "enable": "true"},
    ).json()
    second = client.post(
        "/api/basic/insertOrUpdateHttp",
        data={"name": "zz_reorder_b", "value": "2", "enable": "true"},
    ).json()
    first_id = str(first["obj"]["id"])
    second_id = str(second["obj"]["id"])

    result = client.post("/api/basic/reorder", data={"kind": "http", "ids": f"{second_id},{first_id}"}).json()
    assert result["success"] is True

    rows = client.post("/api/basic/getHttp").json()["obj"]
    names = [row["name"] for row in rows]
    assert names.index("zz_reorder_b") < names.index("zz_reorder_a")


def test_reorder_rejects_unknown_kind(auth_client: TestClient) -> None:
    result = auth_client.post("/api/basic/reorder", data={"kind": "nope", "ids": "1"}).json()
    assert result["success"] is False


def test_login_and_conf(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    client = _client(tmp_path, monkeypatch)

    # 未登录访问配置接口 -> 401
    assert client.post("/adminPage/conf/loadConf").json()["status"] == "401"

    # 验证码 -> 登录
    assert client.get("/adminPage/login/getCode").status_code == 200
    response = client.post(
        "/adminPage/login/login",
        data={"name": _twice("admin"), "pass": _twice("Admin123456"), "code": _twice("1111")},
    ).json()
    assert response["success"] is True
    assert response["obj"]["name"] == "admin"
    assert "pass" not in response["obj"]

    # 刷新页面后的登录态恢复
    who = client.post("/adminPage/login/whoAmI").json()
    assert who["success"] is True
    assert who["obj"]["name"] == "admin"

    # 首次启动不预填全局参数，生成结果为空
    conf = client.post("/adminPage/conf/loadConf").json()
    assert conf["success"] is True
    assert conf["obj"]["conf"] == ""

    # 用户添加基础/HTTP 参数后才生成对应内容
    client.post("/api/basic/insertOrUpdateBasic", data={"name": "worker_processes", "value": "auto"})
    client.post("/api/basic/insertOrUpdateHttp", data={"name": "include", "value": "mime.types"})
    conf = client.post("/adminPage/conf/loadConf").json()
    assert conf["success"] is True
    assert "worker_processes auto;" in conf["obj"]["conf"]
    assert "include mime.types;" in conf["obj"]["conf"]


def test_wrong_captcha(tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    client = _client(tmp_path, monkeypatch)
    client.get("/adminPage/login/getCode")
    response = client.post(
        "/adminPage/login/login",
        data={"name": _twice("admin"), "pass": _twice("Admin123456"), "code": _twice("0000")},
    ).json()
    assert response["success"] is False
    assert response["msg"] == "验证码不正确"
