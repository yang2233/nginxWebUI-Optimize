"""TCP/UDP 代理：上游类型、保存校验、列表过滤与 stream 配置生成。"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient


def _save_stream_upstream(client: TestClient, name: str = "tcp_backend") -> str:
    saved = client.post(
        "/adminPage/upstream/addOver",
        data={
            "upstreamJson": json.dumps({"name": name, "proxyType": 1, "enable": True}),
            "upstreamServerJson": json.dumps(
                [
                    {"server": "10.0.0.11", "port": 3306, "weight": 1, "enable": 1},
                    {"server": "10.0.0.12", "port": 3306, "status": "backup", "enable": 1},
                ]
            ),
            "upstreamParamJson": "[]",
        },
    ).json()
    assert saved["success"] is True
    page = client.post("/api/upstream/getPage", data={"current": 1, "limit": 10, "proxyType": "1"}).json()["obj"]
    assert page["count"] == 1
    assert page["records"][0]["proxyType"] == 1
    return str(page["records"][0]["id"])


def test_tcp_udp_proxy_flow(auth_client: TestClient, monkeypatch) -> None:
    client = auth_client
    # 在 Windows 上也能验证 UDP / reuseport 配置生成；实际平台限制由单独用例覆盖
    monkeypatch.setattr("app.capabilities.is_windows", lambda: False)
    monkeypatch.setattr("app.capabilities.stream_udp_supported", lambda: True)
    upstream_id = _save_stream_upstream(client)

    server_payload = {
        "listen": "13306",
        "descr": "MySQL 转发",
        "proxyType": 1,
        "proxyUpstreamId": upstream_id,
        "proxyProtocol": 1,
        "reuseport": True,
        "enable": True,
        "serverName": "",
        "rewrite": 0,
        "rewriteListen": "",
        "httpShare": 0,
    }
    saved = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(server_payload, ensure_ascii=False),
            "serverParamJson": json.dumps([{"name": "proxy_timeout", "value": "10s"}]),
            "locationJson": "[]",
        },
    ).json()
    assert saved["success"] is True

    tcp_page = client.post(
        "/api/server/getPage", data={"current": 1, "limit": 10, "proxyType": "1,2"}
    ).json()["obj"]
    assert tcp_page["count"] == 1
    record = tcp_page["records"][0]
    assert record["proxyType"] == 1
    assert record["targetItems"] == [
        {"path": "TCP/UDP", "target": "tcp_backend", "type": 1}
    ]
    http_page = client.post(
        "/api/server/getPage", data={"current": 1, "limit": 10, "proxyType": "0"}
    ).json()["obj"]
    assert http_page["count"] == 0

    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "stream {" in conf
    assert "upstream tcp_backend {" in conf
    assert "server 10.0.0.12:3306 backup;" in conf
    assert "listen 13306 proxy_protocol reuseport;" in conf
    assert "# MySQL 转发" in conf
    assert "proxy_pass tcp_backend;" in conf
    assert "proxy_timeout 10s;" in conf
    assert "log_format nginxwebui_stream" in conf
    assert "access_log logs/13306_tcp_access.log nginxwebui_stream buffer=32k flush=5s;" in conf
    assert "error_log logs/13306_tcp_error.log warn;" in conf
    assert "access_log logs/tcp-access.log" not in conf
    assert "server_name" not in conf
    detail = client.post("/adminPage/server/detail", data={"id": str(record["id"])}).json()["obj"]
    assert detail["server"]["reuseport"] is True

    # UDP 使用同一个 stream 上游，listen 自动追加 udp；proxy_responses 作为普通 Server 参数生成
    server_id = str(record["id"])
    server_payload.update({"id": server_id, "listen": "15353", "proxyType": 2, "proxyProtocol": 0})
    udp_params = [{"name": "proxy_responses", "value": "2"}]
    updated = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(server_payload, ensure_ascii=False),
            "serverParamJson": json.dumps(udp_params),
            "locationJson": "[]",
        },
    ).json()
    assert updated["success"] is True
    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "listen 15353 udp reuseport;" in conf
    assert "# MySQL 转发" in conf
    assert "proxy_responses 2;" in conf
    assert "access_log logs/15353_udp_access.log nginxwebui_stream buffer=32k flush=5s;" in conf
    assert "error_log logs/15353_udp_error.log warn;" in conf

    preview = client.post(
        "/adminPage/server/preview",
        data={
            "serverJson": json.dumps(server_payload, ensure_ascii=False),
            "serverParamJson": json.dumps(udp_params),
            "locationJson": "[]",
        },
    ).json()["obj"]
    assert "proxy_pass tcp_backend;" in preview["conf"]
    assert "# MySQL 转发" in preview["conf"]
    assert "proxy_responses 2;" in preview["conf"]
    assert "access_log logs/15353_udp_access.log nginxwebui_stream buffer=32k flush=5s;" in preview["conf"]

    # nginx 不允许 udp 与 proxy_protocol 同时出现在 listen 上
    bad_protocol = {**server_payload, "proxyProtocol": 1}
    rejected_protocol = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(bad_protocol, ensure_ascii=False),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert rejected_protocol["success"] is False
    assert "PROXY protocol" in rejected_protocol["msg"]

    # TCP/UDP 必须选择 Stream 类型的上游
    http_upstream = client.post(
        "/adminPage/upstream/addOver",
        data={
            "upstreamJson": json.dumps({"name": "http_up", "proxyType": 0, "enable": True}),
            "upstreamServerJson": json.dumps([{"server": "127.0.0.1", "port": 8080, "enable": 1}]),
            "upstreamParamJson": "[]",
        },
    ).json()
    assert http_upstream["success"] is True
    http_page = client.post("/api/upstream/getPage", data={"current": 1, "limit": 10, "proxyType": "0"}).json()["obj"]
    http_upstream_id = str(http_page["records"][0]["id"])

    missing = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps({"listen": "13307", "proxyType": 1, "descr": "no upstream"}),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert missing["success"] is False
    assert "负载均衡" in missing["msg"]

    wrong_type = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(
                {"listen": "13308", "proxyType": 1, "proxyUpstreamId": http_upstream_id}
            ),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert wrong_type["success"] is False
    assert "Stream" in wrong_type["msg"]


def test_tcp_reuseport_can_be_disabled(auth_client: TestClient, monkeypatch) -> None:
    client = auth_client
    monkeypatch.setattr("app.capabilities.is_windows", lambda: False)
    upstream_id = _save_stream_upstream(client, "plain_backend")
    saved = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(
                {
                    "listen": "13307",
                    "proxyType": 1,
                    "proxyUpstreamId": upstream_id,
                    "reuseport": False,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert saved["success"] is True
    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "listen 13307;" in conf
    assert "listen 13307 reuseport" not in conf


def test_tcp_udp_save_generates_ip_access_control(auth_client: TestClient, monkeypatch) -> None:
    """TCP/UDP 保存 IP 访问控制后，stream server 内会生成 allow/deny include。"""
    client = auth_client
    monkeypatch.setattr("app.capabilities.is_windows", lambda: False)
    monkeypatch.setattr("app.capabilities.stream_udp_supported", lambda: True)

    created = client.post(
        "/api/denyAllow/insertOrUpdate",
        data={"name": "TCP 黑名单", "ip": "203.0.113.0/24\n198.51.100.8"},
    ).json()
    assert created["success"] is True
    acl_rows = client.post("/api/denyAllow/getList").json()["obj"]
    deny_id = next(row["id"] for row in acl_rows if row["name"] == "TCP 黑名单")
    upstream_id = _save_stream_upstream(client, "acl_backend")

    for listen, proxy_type in (("13309", 1), ("15354", 2)):
        saved = client.post(
            "/adminPage/server/addOver",
            data={
                "serverJson": json.dumps(
                    {
                        "listen": listen,
                        "proxyType": proxy_type,
                        "proxyUpstreamId": upstream_id,
                        "denyAllow": 1,
                        "denyId": deny_id,
                    }
                ),
                "serverParamJson": "[]",
                "locationJson": "[]",
            },
        ).json()
        assert saved["success"] is True, saved

    loaded = client.post("/adminPage/conf/loadConf").json()["obj"]
    acl_name = f"acl.deny.{deny_id}.conf"
    include = f"include conf.d/{acl_name};"
    assert loaded["conf"].count(include) == 2
    acl_files = [item for item in loaded["fileList"] if item["name"] == acl_name]
    assert len(acl_files) == 1
    assert "deny 203.0.113.0/24;" in acl_files[0]["conf"]
    assert "deny 198.51.100.8;" in acl_files[0]["conf"]
    assert "allow all;" in acl_files[0]["conf"]


def test_tcp_reuseport_omitted_on_windows(auth_client: TestClient, monkeypatch) -> None:
    """Windows 版 nginx 不支持 reuseport，即使数据里开启也不能输出到配置。"""
    client = auth_client
    monkeypatch.setattr("app.capabilities.is_windows", lambda: True)
    upstream_id = _save_stream_upstream(client, "win_backend")
    saved = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(
                {
                    "listen": "13308",
                    "proxyType": 1,
                    "proxyUpstreamId": upstream_id,
                    "reuseport": True,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert saved["success"] is True
    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "listen 13308;" in conf
    assert "listen 13308 reuseport" not in conf


def test_udp_rejected_when_platform_unsupported(auth_client: TestClient, monkeypatch) -> None:
    """Windows 版 nginx 不支持 stream UDP，保存时直接给出明确提示。"""
    client = auth_client
    monkeypatch.setattr("app.capabilities.stream_udp_supported", lambda: False)
    upstream_id = _save_stream_upstream(client, "udp_blocked")

    rejected = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(
                {
                    "listen": "15353",
                    "proxyType": 2,
                    "proxyUpstreamId": upstream_id,
                    "descr": "UDP 转发",
                }
            ),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert rejected["success"] is False
    assert "Windows" in rejected["msg"]
    assert "UDP" in rejected["msg"]
    assert client.get("/adminPage/about/health").json()["streamUdp"] is False

    monkeypatch.setattr("app.capabilities.stream_udp_supported", lambda: True)
    assert client.get("/adminPage/about/health").json()["streamUdp"] is True


def test_upstream_hash_rejects_backup_node(auth_client: TestClient) -> None:
    client = auth_client
    payload = {
        "upstreamJson": json.dumps({"name": "hash_backup", "tactics": "ip_hash", "proxyType": 0}),
        "upstreamServerJson": json.dumps(
            [
                {"server": "127.0.0.1", "port": 8080, "enable": 1},
                {"server": "127.0.0.1", "port": 8081, "status": "backup", "enable": 1},
            ]
        ),
        "upstreamParamJson": "[]",
    }
    rejected = client.post("/adminPage/upstream/addOver", data=payload).json()
    assert rejected["success"] is False
    assert "不支持备用节点" in rejected["msg"]

    # least_conn 支持备用节点
    payload["upstreamJson"] = json.dumps(
        {"name": "least_backup", "tactics": "least_conn", "proxyType": 0}
    )
    accepted = client.post("/adminPage/upstream/addOver", data=payload).json()
    assert accepted["success"] is True


def test_upstream_requires_enabled_primary_node(auth_client: TestClient) -> None:
    client = auth_client

    def save(name: str, nodes: list[dict]) -> dict:
        return client.post(
            "/adminPage/upstream/addOver",
            data={
                "upstreamJson": json.dumps({"name": name, "tactics": "", "proxyType": 0}),
                "upstreamServerJson": json.dumps(nodes),
                "upstreamParamJson": "[]",
            },
        ).json()

    no_nodes = save("empty_up", [])
    assert no_nodes["success"] is False
    assert "非备用" in no_nodes["msg"]

    only_backup = save(
        "backup_only",
        [{"server": "1.1.1.1", "port": 80, "status": "backup", "enable": 1}],
    )
    assert only_backup["success"] is False
    assert "非备用" in only_backup["msg"]

    disabled_primary = save(
        "disabled_primary",
        [{"server": "1.1.1.1", "port": 80, "status": "none", "enable": 0}],
    )
    assert disabled_primary["success"] is False

    primary = save(
        "has_primary",
        [
            {"server": "1.1.1.1", "port": 80, "status": "none", "enable": 1},
            {"server": "1.1.1.2", "port": 80, "status": "backup", "enable": 1},
        ],
    )
    assert primary["success"] is True


def test_tcp_proxy_inherits_global_stream_params(auth_client: TestClient) -> None:
    """TCP/UDP 代理不预填 Server 参数；未覆盖时继承全局 Stream 参数。"""
    client = auth_client
    upstream_id = _save_stream_upstream(client, "inherit_backend")
    defaults = [
        ("proxy_connect_timeout", "30s"),
        ("proxy_timeout", "10m"),
        ("proxy_buffer_size", "32k"),
        ("tcp_nodelay", "on"),
    ]
    for name, value in defaults:
        saved = client.post(
            "/api/basic/insertOrUpdateStream",
            data={"name": name, "value": value, "enable": "true"},
        ).json()
        assert saved["success"] is True

    server_payload = {
        "listen": "19000",
        "descr": "继承全局 Stream 参数",
        "proxyType": 1,
        "proxyUpstreamId": upstream_id,
        "proxyProtocol": 0,
        "reuseport": True,
        "enable": True,
    }
    saved = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(server_payload, ensure_ascii=False),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert saved["success"] is True

    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    stream = conf[conf.index("stream {") :]
    server_start = stream.index("server {")
    global_stream, server_block = stream[:server_start], stream[server_start:]
    for name, value in defaults:
        line = f"{name} {value};"
        assert line in global_stream
        assert line not in server_block


def test_tcp_proxy_custom_logs_override_auto_logs(auth_client: TestClient) -> None:
    client = auth_client
    upstream_id = _save_stream_upstream(client, "custom_log_backend")
    payload = {
        "listen": "20000",
        "descr": "自定义日志",
        "proxyType": 1,
        "proxyUpstreamId": upstream_id,
        "proxyProtocol": 0,
        "reuseport": True,
        "enable": True,
    }
    params = [
        {"name": "access_log", "value": "off", "position": 0},
        {"name": "error_log", "value": "logs/custom_tcp_error.log info", "position": 0},
    ]
    saved = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(payload, ensure_ascii=False),
            "serverParamJson": json.dumps(params, ensure_ascii=False),
            "locationJson": "[]",
        },
    ).json()
    assert saved["success"] is True

    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "access_log logs/20000_tcp_access.log" not in conf
    assert "error_log logs/20000_tcp_error.log" not in conf
    assert "access_log off;" in conf
    assert "error_log logs/custom_tcp_error.log info;" in conf


def test_tcp_proxy_log_fields_are_saved_and_used(auth_client: TestClient) -> None:
    client = auth_client
    upstream_id = _save_stream_upstream(client, "log_field_backend")
    payload = {
        "listen": "21000",
        "descr": "表单日志",
        "proxyType": 1,
        "proxyUpstreamId": upstream_id,
        "proxyProtocol": 0,
        "reuseport": True,
        "enable": True,
        "accessLog": "logs/custom_access.log nginxwebui_stream buffer=32k flush=5s",
        "errorLog": "logs/custom_error.log info",
    }
    saved = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(payload, ensure_ascii=False),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert saved["success"] is True

    page = client.post("/api/server/getPage", data={"current": 1, "limit": 10, "proxyType": "1,2"}).json()["obj"]
    record = page["records"][0]
    assert record["accessLog"] == "logs/custom_access.log nginxwebui_stream buffer=32k flush=5s"
    assert record["errorLog"] == "logs/custom_error.log info"

    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "access_log logs/21000_custom_access.log nginxwebui_stream buffer=32k flush=5s;" in conf
    assert "error_log logs/21000_custom_error.log info;" in conf
    assert "access_log logs/21000_tcp_access.log" not in conf

    bad = dict(payload, accessLog="logs/bad.log; include x")
    rejected = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(bad, ensure_ascii=False),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert rejected["success"] is False
    assert "访问日志不能包含分号或花括号" in rejected["msg"]


def test_tcp_proxy_reuses_global_stream_log_format(auth_client: TestClient) -> None:
    """全局 Stream 已有同名 log_format 时不再自动生成，避免 nginx 重复定义。"""
    client = auth_client
    upstream_id = _save_stream_upstream(client, "format_backend")
    custom = "nginxwebui_stream '$remote_addr [$time_local] $protocol $status'"
    saved_stream = client.post(
        "/api/basic/insertOrUpdateStream",
        data={"name": "log_format", "value": custom, "enable": "true"},
    ).json()
    assert saved_stream["success"] is True

    payload = {
        "listen": "22000",
        "descr": "全局日志格式",
        "proxyType": 1,
        "proxyUpstreamId": upstream_id,
        "proxyProtocol": 0,
        "reuseport": True,
        "enable": True,
    }
    saved = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(payload, ensure_ascii=False),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert saved["success"] is True

    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert conf.count("log_format nginxwebui_stream") == 1
    assert custom + ";" in conf
    assert "access_log logs/22000_tcp_access.log nginxwebui_stream buffer=32k flush=5s;" in conf
