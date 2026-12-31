"""IP 黑白名单：校验、引用保护、全局访问控制与 nginx 生成。"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app import dbops
from app import tables as T
from app.nginx.builder import ConfBuilder
from app.repo import Repo
from app.services import settings as settings_service


def _create(client: TestClient, name: str, ip: str) -> dict:
    return client.post("/api/denyAllow/insertOrUpdate", data={"name": name, "ip": ip}).json()


def test_ip_list_validation_dedup_and_usage(auth_client: TestClient) -> None:
    client = auth_client

    invalid = _create(client, "坏名单", "192.168.1.1\n999.1.1.1")
    assert invalid["success"] is False
    assert "有效的 IP" in invalid["msg"]

    created = _create(client, "办公网", "192.168.1.0/24\n10.0.0.8\n192.168.1.0/24")
    assert created["success"] is True
    rows = client.post("/api/denyAllow/getList").json()["obj"]
    row = next(item for item in rows if item["name"] == "办公网")
    assert row["ip"] == "192.168.1.0/24\n10.0.0.8"
    assert row["usage"] == 0

    duplicate = _create(client, "办公网", "10.0.0.9")
    assert duplicate["success"] is False
    assert "重复" in duplicate["msg"]

    # 设置为 HTTP 黑名单后，名单被引用
    saved = client.post(
        "/api/denyAllow/setAccess",
        data={"kind": "http", "mode": 1, "denyId": row["id"]},
    ).json()
    assert saved["success"] is True
    access = client.post("/api/denyAllow/getAccess").json()["obj"]
    assert access["http"]["mode"] == 1
    assert access["http"]["denyId"] == row["id"]

    rows = client.post("/api/denyAllow/getList").json()["obj"]
    assert next(item for item in rows if item["id"] == row["id"])["usage"] >= 1

    # 被引用时不能删除
    denied = client.post("/api/denyAllow/del", data={"id": row["id"]}).json()
    assert denied["success"] is False
    assert "使用" in denied["msg"]

    assert client.post(
        "/api/denyAllow/setAccess", data={"kind": "http", "mode": 0}
    ).json()["success"] is True
    assert client.post("/api/denyAllow/del", data={"id": row["id"]}).json()["success"] is True


def test_http_stream_and_server_access_generation(defaults) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        deny_id = dbops.insert_row(
            conn, T.deny_allow, {"name": "黑名单", "ip": "203.0.113.8\n198.51.100.0/24"}
        )
        allow_id = dbops.insert_row(conn, T.deny_allow, {"name": "白名单", "ip": "192.0.2.0/24"})
        dbops.insert_row(
            conn,
            T.server,
            {
                "server_name": "acl.example.com",
                "listen": "80",
                "proxy_type": "0",
                "enable": "true",
                "deny_allow": "2",
                "allow_id": allow_id,
            },
        )
        settings_service.set_value(conn, "denyAllow", "3")
        settings_service.set_value(conn, "denyId", deny_id)
        settings_service.set_value(conn, "allowId", allow_id)
        settings_service.set_value(conn, "denyAllowStream", "1")
        settings_service.set_value(conn, "denyIdStream", deny_id)

    with defaults.connect() as conn:
        result = ConfBuilder(Repo(conn)).build_conf()

    files = {item.name: item.conf for item in result.file_list}
    http_acl = files[f"acl.allow.{allow_id}.deny.{deny_id}.conf"]
    stream_acl = files[f"acl.deny.{deny_id}.conf"]
    server_acl = files[f"acl.allow.{allow_id}.conf"]

    assert "allow 192.0.2.0/24;" in http_acl
    assert "deny 203.0.113.8;" in http_acl
    assert "deny 198.51.100.0/24;" in http_acl
    assert "allow all;" not in http_acl

    assert "deny 203.0.113.8;" in stream_acl
    assert "allow all;" in stream_acl

    assert "allow 192.0.2.0/24;" in server_acl
    assert "deny all;" in server_acl


def test_same_acl_list_is_shared_by_http_tcp_udp_and_forward(defaults) -> None:  # noqa: ANN001
    """同一名单 + 同一模式只生成一份 ACL 文件；TCP/UDP 也使用该 include。"""
    with defaults.connect() as conn:
        deny_id = dbops.insert_row(
            conn, T.deny_allow, {"name": "共享黑名单", "ip": "1.1.1.1\n2.2.2.2"}
        )
        upstream_id = dbops.insert_row(
            conn, T.upstream, {"name": "stream_up", "proxy_type": "1", "enable": "true"}
        )
        dbops.insert_row(
            conn,
            T.upstream_server,
            {
                "upstream_id": upstream_id,
                "server": "10.0.0.11",
                "port": "3306",
                "weight": "1",
                "enable": "1",
            },
        )
        for server_name in ("a.example.com", "b.example.com"):
            dbops.insert_row(
                conn,
                T.server,
                {
                    "server_name": server_name,
                    "listen": "80",
                    "proxy_type": "0",
                    "enable": "true",
                    "deny_allow": "1",
                    "deny_id": deny_id,
                },
            )
        for listen, proxy_type in (("13306", "1"), ("15353", "2")):
            dbops.insert_row(
                conn,
                T.server,
                {
                    "listen": listen,
                    "proxy_type": proxy_type,
                    "proxy_upstream_id": upstream_id,
                    "enable": "true",
                    "deny_allow": "1",
                    "deny_id": deny_id,
                },
            )
        dbops.insert_row(
            conn,
            T.forward,
            {
                "name": "共享名单代理",
                "listen": "3128",
                "enable": "true",
                "deny_allow": "1",
                "deny_id": deny_id,
            },
        )

    with defaults.connect() as conn:
        result = ConfBuilder(Repo(conn)).build_conf(decompose=True)

    files = {item.name: item.conf for item in result.file_list}
    acl_name = f"acl.deny.{deny_id}.conf"
    acl_files = [item.name for item in result.file_list if item.name.startswith("acl.")]
    assert acl_files == [acl_name]
    acl = files[acl_name]
    assert acl.count("deny 1.1.1.1;") == 1
    assert acl.count("deny 2.2.2.2;") == 1
    assert acl.count("allow all;") == 1

    include_line = f"include conf.d/{acl_name};"
    for name in (
        "a.example.com.conf",
        "b.example.com.conf",
        "tcp.13306.conf",
        "udp.15353.conf",
        "forward.3128.conf",
    ):
        assert name in files, name
        assert files[name].count(include_line) == 1, name
    assert result.conf.count(include_line) == 0


def test_access_rejects_missing_and_mismatched_lists(auth_client: TestClient) -> None:
    client = auth_client
    first = _create(client, "名单A", "10.0.0.0/8")
    second = _create(client, "名单B", "192.168.0.0/16")
    assert first["success"] and second["success"]
    rows = client.post("/api/denyAllow/getList").json()["obj"]
    list_a = next(item["id"] for item in rows if item["name"] == "名单A")
    list_b = next(item["id"] for item in rows if item["name"] == "名单B")

    missing = client.post(
        "/api/denyAllow/setAccess", data={"kind": "http", "mode": 1}
    ).json()
    assert missing["success"] is False
    assert "黑名单" in missing["msg"]

    same = client.post(
        "/api/denyAllow/setAccess",
        data={"kind": "http", "mode": 3, "denyId": list_a, "allowId": list_a},
    ).json()
    assert same["success"] is False
    assert "不能选择同一个" in same["msg"]

    ok = client.post(
        "/api/denyAllow/setAccess",
        data={"kind": "stream", "mode": 2, "denyId": list_a, "allowId": list_b},
    ).json()
    assert ok["success"] is True
    access = client.post("/api/denyAllow/getAccess").json()["obj"]
    assert access["stream"] == {"mode": 2, "denyId": "", "allowId": list_b}


def test_server_save_persists_ip_access_control(auth_client: TestClient) -> None:
    import json

    client = auth_client
    created = _create(client, "server 黑名单", "203.0.113.0/24")
    assert created["success"] is True
    rows = client.post("/api/denyAllow/getList").json()["obj"]
    deny_id = next(item["id"] for item in rows if item["name"] == "server 黑名单")

    saved = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "acl-api.example.com",
                    "listen": "80",
                    "proxyType": 0,
                    "enable": True,
                    "denyAllow": 1,
                    "denyId": deny_id,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert saved["success"] is True, saved

    pages = client.post("/api/server/getPage", data={"current": 1, "limit": 10}).json()["obj"]
    server = next(item for item in pages["records"] if item["serverName"] == "acl-api.example.com")
    detail = client.post("/adminPage/server/detail", data={"id": server["id"]}).json()["obj"]["server"]
    assert detail["denyAllow"] == 1
    assert detail["denyId"] == deny_id

    missing = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "acl-bad.example.com",
                    "listen": "81",
                    "proxyType": 0,
                    "denyAllow": 1,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert missing["success"] is False
    assert "黑名单" in missing["msg"]


def test_server_preview_skips_acl_until_lists_selected(auth_client: TestClient) -> None:
    """预览时访问控制开启但名单未选，不应生成空名单 include，也不应让预览报错。"""
    client = auth_client
    base = {"serverName": "preview-acl.example.com", "listen": "80", "proxyType": 0, "enable": True}

    preview = client.post(
        "/adminPage/server/preview",
        data={
            "serverJson": json.dumps({**base, "denyAllow": 1, "denyId": ""}),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert preview["success"] is True, preview
    assert "include conf.d/acl." not in preview["obj"]["conf"]

    created = _create(client, "服务器预览名单", "203.0.113.0/24")
    assert created["success"] is True
    rows = client.post("/api/denyAllow/getList").json()["obj"]
    deny_id = next(row["id"] for row in rows if row["name"] == "服务器预览名单")

    selected = client.post(
        "/adminPage/server/preview",
        data={
            "serverJson": json.dumps({**base, "denyAllow": 1, "denyId": deny_id}),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert selected["success"] is True, selected
    assert f"include conf.d/acl.deny.{deny_id}.conf;" in selected["obj"]["conf"]


def test_list_form_can_apply_http_stream_and_show_areas(auth_client: TestClient) -> None:
    client = auth_client

    black = _create(client, "HTTP 黑名单", "203.0.113.0/24")
    assert black["success"] is True
    rows = client.post("/api/denyAllow/getList").json()["obj"]
    black_id = next(item["id"] for item in rows if item["name"] == "HTTP 黑名单")

    # 通过新增窗口直接指定 HTTP 黑名单
    updated = client.post(
        "/api/denyAllow/insertOrUpdate",
        data={
            "id": black_id,
            "name": "HTTP 黑名单",
            "ip": "203.0.113.0/24",
            "applyHttp": "1",
        },
    ).json()
    assert updated["success"] is True

    rows = client.post("/api/denyAllow/getList").json()["obj"]
    row = next(item for item in rows if item["id"] == black_id)
    assert row["applyHttp"] == 1
    assert "HTTP 全局 · 黑名单" in row["areas"]
    access = client.post("/api/denyAllow/getAccess").json()["obj"]
    assert access["http"] == {"mode": 1, "denyId": black_id, "allowId": ""}

    # 第二份名单作为白名单后，自动组成黑白名单
    white = _create(client, "HTTP 白名单", "198.51.100.0/24")
    assert white["success"] is True
    rows = client.post("/api/denyAllow/getList").json()["obj"]
    white_id = next(item["id"] for item in rows if item["name"] == "HTTP 白名单")
    client.post(
        "/api/denyAllow/insertOrUpdate",
        data={
            "id": white_id,
            "name": "HTTP 白名单",
            "ip": "198.51.100.0/24",
            "applyHttp": "2",
            "applyStream": "1",
        },
    )
    access = client.post("/api/denyAllow/getAccess").json()["obj"]
    assert access["http"] == {"mode": 3, "denyId": black_id, "allowId": white_id}
    assert access["stream"] == {"mode": 1, "denyId": white_id, "allowId": ""}

    rows = client.post("/api/denyAllow/getList").json()["obj"]
    black_row = next(item for item in rows if item["id"] == black_id)
    white_row = next(item for item in rows if item["id"] == white_id)
    assert "HTTP 全局 · 黑名单" in black_row["areas"]
    assert "HTTP 全局 · 白名单" in white_row["areas"]
    assert "Stream 全局 · 黑名单" in white_row["areas"]

    # 把白名单撤销后，HTTP 回到只有黑名单
    client.post(
        "/api/denyAllow/insertOrUpdate",
        data={
            "id": white_id,
            "name": "HTTP 白名单",
            "ip": "198.51.100.0/24",
            "applyHttp": "0",
            "applyStream": "0",
        },
    )
    access = client.post("/api/denyAllow/getAccess").json()["obj"]
    assert access["http"] == {"mode": 1, "denyId": black_id, "allowId": ""}
    assert access["stream"] == {"mode": 0, "denyId": "", "allowId": ""}

    # 反向代理引用也会出现在应用区域列
    server = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "area.example.com",
                    "listen": "82",
                    "proxyType": 0,
                    "denyAllow": 1,
                    "denyId": black_id,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert server["success"] is True
    rows = client.post("/api/denyAllow/getList").json()["obj"]
    black_row = next(item for item in rows if item["id"] == black_id)
    assert any("反向代理 area.example.com" in area for area in black_row["areas"])


def test_deny_list_description_is_persisted(auth_client: TestClient) -> None:
    client = auth_client
    created = client.post(
        "/api/denyAllow/insertOrUpdate",
        data={"name": "带注释名单", "ip": "192.0.2.0/24", "descr": "办公网固定出口"},
    ).json()
    assert created["success"] is True

    rows = client.post("/api/denyAllow/getList").json()["obj"]
    row = next(item for item in rows if item["name"] == "带注释名单")
    assert row["descr"] == "办公网固定出口"
