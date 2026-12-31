"""管理员 / 参数模板 / 黑白名单 / 密码文件 / 静态站点。"""

from __future__ import annotations

import base64
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient


def _twice(value: str) -> str:
    return base64.b64encode(base64.b64encode(value.encode("utf-8"))).decode("ascii")


def test_admin_password_change(auth_client: TestClient) -> None:
    client = auth_client

    # 用户管理接口已移除，系统只保留 admin 一个账号
    assert client.post("/adminPage/admin/getPage", data={"curr": 1, "limit": 10}).status_code == 404
    with client.app.state.db.connect() as conn:
        from sqlalchemy import select

        from app import tables as T

        names = [row[0] for row in conn.execute(select(T.admin.c.name))]
    assert names == ["admin"]

    # 修改密码：必须验证旧密码，且新密码有强度要求
    wrong = client.post(
        "/adminPage/admin/changePassword",
        data={"oldPass": "bad-pass", "newPass": "NewPass123"},
    ).json()
    assert wrong["success"] is False
    assert "原密码" in wrong["msg"]

    weak = client.post(
        "/adminPage/admin/changePassword",
        data={"oldPass": "Admin123456", "newPass": "12345678"},
    ).json()
    assert weak["success"] is False

    changed = client.post(
        "/adminPage/admin/changePassword",
        data={"oldPass": "Admin123456", "newPass": "NewPass123"},
    ).json()
    assert changed["success"] is True

    # 用新密码重新登录
    client.post("/adminPage/login/loginOut")
    client.get("/adminPage/login/getCode")
    relogin = client.post(
        "/adminPage/login/login",
        data={
            "name": _twice("admin"),
            "pass": _twice("NewPass123"),
            "code": _twice("1111"),
        },
    ).json()
    assert relogin["success"] is True


def test_template_crud(auth_client: TestClient) -> None:
    client = auth_client

    saved = client.post(
        "/adminPage/template/addOver",
        data={
            "name": "安全头",
            "def": "server",
            "isDefault": "1",
            "paramJson": json.dumps(
                [
                    {"name": "add_header", "value": "X-Frame-Options SAMEORIGIN"},
                    {"name": "add_header", "value": "X-Content-Type-Options nosniff"},
                ]
            ),
        },
    ).json()
    assert saved["success"] is True

    templates = client.post("/adminPage/template/getTemplate").json()["obj"]
    assert len(templates) == 1
    assert templates[0]["def"] == "server"
    assert templates[0]["defaultServer"] is True
    template_id = templates[0]["id"]

    detail = client.post("/adminPage/template/detail", data={"id": template_id}).json()["obj"]
    assert detail["count"] == 2
    assert len(detail["paramList"]) == 2

    # 标记为默认后，新建反向代理时可以直接拿到 server 模板及参数
    defaults = client.post("/adminPage/template/defaults").json()["obj"]
    assert [item["id"] for item in defaults["server"]] == [template_id]
    assert len(defaults["server"][0]["paramList"]) == 2

    # location 模板单独标记
    client.post(
        "/adminPage/template/addOver",
        data={
            "name": "代理头",
            "def": "location",
            "isDefault": "1",
            "paramJson": json.dumps([{"name": "proxy_set_header", "value": "Host $host"}]),
        },
    )
    defaults = client.post("/adminPage/template/defaults").json()["obj"]
    assert len(defaults["location"]) == 1
    assert defaults["location"][0]["name"] == "代理头"
    all_templates = client.post("/adminPage/template/getTemplate").json()["obj"]
    location_template_id = next(item["id"] for item in all_templates if item["name"] == "代理头")

    # 模板参数会在生成配置时展开（挂在 server 上的模板）
    client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps({"serverName": "tpl.a.com", "listen": "8099", "proxyType": 0, "enable": True}),
            "serverParamJson": json.dumps([{"name": "x", "value": "1", "templateValue": template_id}]),
            "locationJson": "[]",
        },
    )
    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert conf.count("add_header X-Frame-Options SAMEORIGIN;") == 1

    duplicate = client.post(
        "/adminPage/template/addOver",
        data={"name": "安全头", "def": "server", "paramJson": "[]"},
    ).json()
    assert duplicate["success"] is False

    assert client.post("/adminPage/template/del", data={"id": template_id}).json()["success"]
    assert client.post("/adminPage/template/del", data={"id": location_template_id}).json()["success"]
    defaults = client.post("/adminPage/template/defaults").json()["obj"]
    assert defaults == {"server": [], "location": []}


def test_deny_allow_dedup(auth_client: TestClient) -> None:
    client = auth_client
    assert client.post(
        "/api/denyAllow/insertOrUpdate",
        data={"name": "内网", "ip": "10.0.0.1\n 10.0.0.2 \n10.0.0.1\n"},
    ).json()["success"]

    rows = client.post("/api/denyAllow/getList").json()["obj"]
    assert len(rows) == 1
    assert rows[0]["ip"].split("\n") == ["10.0.0.1", "10.0.0.2"]

    assert client.post("/api/denyAllow/del", data={"id": rows[0]["id"]}).json()["success"]


def test_password_file(auth_client: TestClient, tmp_path: Path) -> None:
    client = auth_client

    assert client.post(
        "/api/password/insertOrUpdate",
        data={"name": "site1", "pass": "secret", "descr": "测试"},
    ).json()["success"]

    rows = client.post("/api/password/getList").json()["obj"]
    assert len(rows) == 1
    path = Path(rows[0]["path"])
    assert path.is_file()
    content = path.read_text(encoding="utf-8")
    assert content.startswith("site1:")

    # 名字重复被拒绝
    duplicate = client.post(
        "/api/password/insertOrUpdate",
        data={"name": "site1", "pass": "x"},
    ).json()
    assert duplicate["success"] is False

    assert client.post("/api/password/del", data={"id": rows[0]["id"]}).json()["success"]
    assert not path.exists()


def test_www_zip(auth_client: TestClient, tmp_path: Path) -> None:
    client = auth_client

    archive = tmp_path / "site.zip"
    with zipfile.ZipFile(archive, "w") as zip_file:
        zip_file.writestr("index.html", "<h1>hello</h1>")

    # 目标目录白名单：从 getBases 取服务数据目录，在其下建站点
    bases = client.post("/api/www/getBases").json()["obj"]
    data_base = next(base for base in bases if base["key"] == "data")
    target = Path(data_base["dir"]) / "site"
    assert client.post(
        "/api/www/addOver",
        data={"dir": str(target), "dirTemp": str(archive), "descr": "测试站点"},
    ).json()["success"]
    assert (target / "index.html").read_text(encoding="utf-8") == "<h1>hello</h1>"

    rows = client.post("/api/www/getList").json()["obj"]
    assert len(rows) == 1

    # 再次上传新包：旧文件被清掉、自动生成快照、新文件生效（不再有独立清空接口）
    archive2 = tmp_path / "site-v2.zip"
    with zipfile.ZipFile(archive2, "w") as zip_file:
        zip_file.writestr("new.html", "<h1>v2</h1>")
    again = client.post(
        "/api/www/addOver",
        data={"id": rows[0]["id"], "dir": str(target), "dirTemp": str(archive2)},
    ).json()
    assert again["success"] is True
    assert not (target / "index.html").exists()
    assert (target / "new.html").read_text(encoding="utf-8") == "<h1>v2</h1>"
    backups = client.post("/api/www/getBackups", data={"id": rows[0]["id"]}).json()["obj"]
    assert len(backups) == 1
    assert client.post("/api/www/clean", data={"id": rows[0]["id"]}).status_code == 404

    assert client.post("/api/www/del", data={"id": rows[0]["id"]}).json()["success"]


def test_upload_lands_in_home_temp(auth_client: TestClient) -> None:
    """上传临时文件应落在服务数据目录 temp 下，而不是进程当前目录。"""
    client = auth_client
    settings = client.app.state.settings
    result = client.post(
        "/adminPage/main/upload",
        files={"file": ("probe.zip", b"PK\x03\x04probe", "application/zip")},
    ).json()
    assert result["success"] is True
    uploaded = Path(result["obj"])
    assert uploaded.is_file()
    assert uploaded.is_relative_to(Path(settings.temp_dir).resolve())
