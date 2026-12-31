"""配置上线页：路径、校验、替换、拆分 conf.d。"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient


def _fake_runner(result: tuple[int, str]):
    def run(_args, *, timeout=30):  # noqa: ANN001, ARG001
        return result

    return run


def _setup_paths(client: TestClient, home: Path) -> dict:
    fake_exe = home / "nginx.exe"
    fake_exe.write_text("", encoding="utf-8")
    response = client.post(
        "/adminPage/conf/saveCmd",
        data={
            "nginxPath": str(home / "nginx.conf"),
            "nginxExe": str(fake_exe),
            "nginxDir": str(home),
        },
    ).json()
    assert response["success"] is True
    return response["obj"]


def test_path_settings_and_status(auth_client: TestClient, tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    client = auth_client
    home = tmp_path / "home"

    paths = _setup_paths(client, home)
    assert paths["nginxPath"].endswith("nginx.conf")
    assert paths["nginxExe"].endswith("nginx.exe")

    key = client.post("/adminPage/conf/getKey", data={"key": "nginxPath"}).json()
    assert key["obj"].endswith("nginx.conf")

    rejected = client.post(
        "/adminPage/conf/saveCmd",
        data={"nginxPath": "", "nginxExe": "C:/Windows/System32/cmd.exe", "nginxDir": ""},
    ).json()
    assert rejected["success"] is True
    assert rejected["obj"] == {"nginxPath": "", "nginxExe": "", "nginxDir": ""}

    monkeypatch.setattr("app.services.conf.exec_service.run", _fake_runner((0, "nginx.exe  1234 Console")))
    status = client.post("/adminPage/conf/nginxStatus").json()
    assert "运行中" in status["obj"]


def test_run_nginx_cmd(auth_client: TestClient, tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    client = auth_client
    home = tmp_path / "home"
    _setup_paths(client, home)

    started: list[list[str]] = []

    def fake_start(args: list[str]) -> tuple[int, str]:
        started.append(args)
        return 0, ""

    monkeypatch.setattr("app.services.conf.exec_service.start_detached", fake_start)
    response = client.post("/adminPage/conf/runCmd", data={"cmd": "startNormal", "type": ""})
    assert response.status_code == 200
    payload = response.json()
    assert payload["success"] is True
    assert "运行成功" in payload["obj"]
    assert started
    assert started[0][1] == "-c"
    assert started[0][2].endswith("nginx.conf")
    assert started[0][3] == "-p"

    monkeypatch.setattr("app.services.conf.exec_service.run", _fake_runner((0, "stopping")))
    stopped = client.post("/adminPage/conf/runCmd", data={"cmd": "stopNormal", "type": ""}).json()
    assert stopped["success"] is True
    assert "运行成功" in stopped["obj"]


def test_check_and_replace(auth_client: TestClient, tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    client = auth_client
    home = tmp_path / "home"
    _setup_paths(client, home)
    # 全局参数不再预填，这里显式添加一条，便于断言生成/替换结果
    client.post("/api/basic/insertOrUpdateBasic", data={"name": "worker_processes", "value": "auto"})

    monkeypatch.setattr(
        "app.services.conf.exec_service.run",
        _fake_runner((0, "nginx: configuration file test is successful")),
    )
    checked = client.post("/adminPage/conf/check", data={"json": ""}).json()
    assert checked["success"] is True
    assert "校验成功" in checked["obj"]

    monkeypatch.setattr("app.services.conf.exec_service.run", _fake_runner((1, "[emerg] unknown directive")))
    failed = client.post("/adminPage/conf/check", data={"json": ""}).json()
    assert failed["success"] is False
    assert "校验失败" in failed["msg"]

    replaced = client.post("/adminPage/conf/replace", data={"json": ""}).json()
    assert replaced["success"] is True
    assert (home / "nginx.conf").read_text(encoding="utf-8").startswith("worker_processes auto;")
    assert (home / "fastcgi.conf").exists()

    # 上线前自动备份的是替换前的线上文件
    backups = client.post("/adminPage/backup/nginx/getPage", data={"curr": 1, "limit": 10}).json()["obj"]
    assert backups["count"] == 1
    assert backups["records"][0]["fileCount"] >= 1


def test_replace_rejects_directory(auth_client: TestClient, tmp_path: Path) -> None:  # noqa: ANN001
    client = auth_client
    home = tmp_path / "home"
    _setup_paths(client, home)

    payload = {
        "nginxPath": str(home),
        "nginxContent": "",
        "subContent": [],
        "subName": [],
    }
    result = client.post("/adminPage/conf/replace", data={"json": json.dumps(payload)}).json()
    assert result["success"] is False
    assert "文件夹" in result["msg"]


def test_decompose_and_load_org(auth_client: TestClient, tmp_path: Path, monkeypatch) -> None:  # noqa: ANN001
    client = auth_client
    home = tmp_path / "home"
    _setup_paths(client, home)

    client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps({"serverName": "d.a.com", "listen": "8091", "proxyType": 0, "enable": True}),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    )
    assert client.post("/adminPage/conf/decompose", data={"decompose": "true"}).json()["success"]
    conf = client.post("/adminPage/conf/loadConf").json()["obj"]
    assert [item["name"] for item in conf["fileList"]] == ["d.a.com.conf"]

    assert client.post("/adminPage/conf/replace", data={"json": ""}).json()["success"]
    assert (home / "conf.d" / "d.a.com.conf").is_file()

    stale = home / "conf.d" / "stale.a.com.conf"
    stale.write_text("server { listen 8099; }\n", encoding="utf-8")
    main_conf = (home / "nginx.conf").read_text(encoding="utf-8")
    (home / "nginx.conf").write_text(
        main_conf + "\ninclude conf.d/stale.a.com.conf;\n",
        encoding="utf-8",
    )
    assert client.post("/adminPage/conf/replace", data={"json": ""}).json()["success"]
    assert stale.is_file() is False
    assert (home / "conf.d" / "d.a.com.conf").is_file()

    (home / "nginx.conf").write_text("# custom on disk", encoding="utf-8")
    (home / "conf.d" / "d.a.com.conf").unlink()
    (home / "conf.d" / "manual-only.conf").write_text(
        "server { listen 8095; }\n", encoding="utf-8"
    )
    org = client.post("/adminPage/conf/loadOrg", data={"nginxPath": str(home / "nginx.conf")}).json()
    assert org["success"] is True
    assert org["obj"]["conf"] == "# custom on disk"
    assert [item["name"] for item in org["obj"]["fileList"]] == ["manual-only.conf"]

    assert client.post("/adminPage/conf/decompose", data={"decompose": "false"}).json()["success"]
