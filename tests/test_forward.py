from __future__ import annotations

import json
import os

import pytest

from app import dbops
from app import tables as T
from app.nginx.builder import ConfBuilder
from app.repo import Repo
from app.services import forward as forward_service
from app.services import settings as settings_service

REUSEPORT = "" if os.name == "nt" else " reuseport"


def _insert_forward(conn, **overrides) -> str:  # noqa: ANN001
    data = {
        "name": "办公网代理",
        "listen": "3128",
        "resolver": "223.5.5.5 8.8.8.8",
        "enable": "true",
        "deny_allow": "0",
        "seq": "1",
    }
    data.update(overrides)
    return dbops.insert_row(conn, T.forward, data)


# ---------------------------------------------------------------- 配置生成
def test_forward_server_is_emitted_into_http_block(defaults) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        _insert_forward(conn)

    with defaults.connect() as conn:
        conf = ConfBuilder(Repo(conn)).build_conf().conf

    assert "resolver 223.5.5.5 8.8.8.8 valid=30s ipv6=off;" in conf
    assert f"listen 3128{REUSEPORT};" in conf
    assert "proxy_pass $scheme://$http_host$request_uri;" in conf
    # 旧数据不再自动补 header / 超时 / buffering，日志默认按端口区分
    assert "proxy_set_header Host $host;" not in conf
    assert "proxy_set_header Proxy-Connection" not in conf
    assert "proxy_read_timeout 60s;" not in conf
    assert "proxy_buffering off;" not in conf
    assert "access_log logs/3128_proxy_access.log combined buffer=32k flush=5s;" in conf
    assert "error_log logs/3128_proxy_error.log warn;" in conf

    # server 必须位于 http 块内部（正向代理是 http 级 server）
    http_index = conf.index("http {")
    assert conf.index(f"listen 3128{REUSEPORT};") > http_index
    assert "\n}" in conf[http_index:]


def test_forward_server_params_are_emitted(defaults) -> None:  # noqa: ANN001
    """server 级自定义参数：前置写在 listen 前，其余写在 location 前，支持原始配置。"""
    with defaults.connect() as conn:
        _insert_forward(
            conn,
            server_param_json=json.dumps(
                [
                    {"name": "proxy_set_header", "value": "X-Before 1", "position": 1},
                    {"name": "client_max_body_size", "value": "10m", "position": 0},
                    {"name": "__raw__", "value": "add_header X-Raw 1;", "position": 0},
                ]
            ),
        )

    with defaults.connect() as conn:
        conf = ConfBuilder(Repo(conn)).build_conf().conf

    assert "proxy_set_header X-Before 1;" in conf
    assert "client_max_body_size 10m;" in conf
    assert "add_header X-Raw 1;" in conf
    assert conf.index("proxy_set_header X-Before 1;") < conf.index("listen 3128")
    assert conf.index("client_max_body_size 10m;") < conf.index("location / {")


def test_forward_default_logs_are_distinguished_by_port(defaults) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        _insert_forward(conn, listen="3128", name="A", seq="2")
        _insert_forward(conn, listen="3129", name="B", seq="3")

    with defaults.connect() as conn:
        conf = ConfBuilder(Repo(conn)).build_conf().conf

    assert "access_log logs/3128_proxy_access.log combined buffer=32k flush=5s;" in conf
    assert "access_log logs/3129_proxy_access.log combined buffer=32k flush=5s;" in conf
    assert "error_log logs/3128_proxy_error.log warn;" in conf
    assert "error_log logs/3129_proxy_error.log warn;" in conf


def test_forward_connect_and_advanced_options(defaults) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        _insert_forward(
            conn,
            listen="3000",
            resolver="119.29.29.29 223.5.5.5",
            resolver_valid="30",
            resolver_ipv6_off="true",
            resolver_timeout="5",
            reuseport="true",
            connect_enable="true",
            connect_allow="443 80",
            connect_timeout="30",
            data_timeout="120",
            ssl_server_name="true",
            http_version="1.1",
            next_upstream="error timeout http_502 http_503",
            next_tries="2",
            next_timeout="10",
            access_log="logs/proxy_access.log combined buffer=32k flush=5s",
            error_log="logs/proxy_error.log warn",
        )

    with defaults.connect() as conn:
        conf = ConfBuilder(Repo(conn)).build_conf().conf

    assert f"listen 3000{REUSEPORT};" in conf
    assert "resolver 119.29.29.29 223.5.5.5 valid=30s ipv6=off;" in conf
    assert "resolver_timeout 5s;" in conf
    assert "proxy_connect;" in conf
    assert "proxy_connect_allow 443 80;" in conf
    assert "proxy_connect_connect_timeout 30s;" in conf
    assert "proxy_connect_data_timeout 120s;" in conf
    assert "proxy_ssl_server_name on;" in conf
    assert "proxy_http_version 1.1;" in conf
    assert "access_log logs/3000_proxy_access.log combined buffer=32k flush=5s;" in conf
    assert "error_log logs/3000_proxy_error.log warn;" in conf
    assert "proxy_pass $scheme://$http_host$request_uri;" in conf
    assert "proxy_set_header Host $host;" not in conf
    assert "proxy_next_upstream error timeout http_502 http_503;" in conf
    assert "proxy_next_upstream_tries 2;" in conf
    assert "proxy_next_upstream_timeout 10s;" in conf


def test_forward_listen_supports_address_and_ipv6(defaults) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        _insert_forward(conn, name="带地址", listen="0.0.0.0:3128", seq="2")
        _insert_forward(conn, name="IPv6", listen="[::]:3129", seq="3")

    with defaults.connect() as conn:
        conf = ConfBuilder(Repo(conn)).build_conf().conf

    assert f"listen 0.0.0.0:3128{REUSEPORT};" in conf
    assert f"listen [::]:3129{REUSEPORT};" in conf


def test_disabled_forward_is_skipped(defaults) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        _insert_forward(conn, enable="false")

    with defaults.connect() as conn:
        conf = ConfBuilder(Repo(conn)).build_conf().conf

    assert "proxy_pass $scheme://$http_host$request_uri;" not in conf


def test_forward_acl_and_basic_auth(defaults) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        deny_id = dbops.insert_row(conn, T.deny_allow, {"name": "黑名单", "ip": "1.2.3.4\n5.6.7.0/24"})
        password_id = dbops.insert_row(
            conn, T.password, {"name": "proxy", "pass": "x", "path": "/data/password/proxy", "descr": "代理认证"}
        )
        _insert_forward(conn, deny_allow="1", deny_id=deny_id, password_id=password_id)

    with defaults.connect() as conn:
        result = ConfBuilder(Repo(conn)).build_conf()

    assert 'auth_basic "代理认证";' in result.conf
    assert "auth_basic_user_file /data/password/proxy;" in result.conf
    acl_name = f"acl.deny.{deny_id}.conf"
    assert f"include conf.d/{acl_name};" in result.conf
    deny_file = next(item for item in result.file_list if item.name == acl_name)
    assert "deny 1.2.3.4;" in deny_file.conf
    assert "deny 5.6.7.0/24;" in deny_file.conf
    assert "allow all;" in deny_file.conf


def test_decompose_writes_forward_conf_file(defaults) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        _insert_forward(conn, name="office")

    with defaults.connect() as conn:
        result = ConfBuilder(Repo(conn)).build_conf(decompose=True)

    # 名称只是页面标签，文件名用 forward + 监听端口，名称不出现在配置中
    assert "include conf.d/forward.3128.conf;" in result.conf
    assert "forward.office.conf" not in result.conf
    assert "office" not in result.conf
    forward_file = next(item for item in result.file_list if item.name == "forward.3128.conf")
    assert "office" not in forward_file.conf
    assert "proxy_pass $scheme://$http_host$request_uri;" in forward_file.conf


def test_forward_custom_params_are_placed_around_builtin_directives(defaults) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        _insert_forward(
            conn,
            forward_param_json=json.dumps(
                [
                    {"name": "proxy_set_header", "value": "X-Before 1", "position": 1},
                    {"name": "proxy_read_timeout", "value": "120s", "position": 0},
                ]
            ),
        )

    with defaults.connect() as conn:
        conf = ConfBuilder(Repo(conn)).build_conf().conf

    before = conf.index("proxy_set_header X-Before 1;")
    proxy_pass = conf.index("proxy_pass $scheme://$http_host$request_uri;")
    after = conf.index("proxy_read_timeout 120s;")
    assert before < proxy_pass < after


def test_forward_location_params_override_builtin(defaults) -> None:  # noqa: ANN001
    """location 参数里与内置指令同名的项覆盖默认值；proxy_pass 不允许覆盖。"""
    with defaults.connect() as conn:
        _insert_forward(
            conn,
            forward_param_json=json.dumps(
                [
                    {"name": "proxy_read_timeout", "value": "120s", "position": 0},
                    {"name": "proxy_buffering", "value": "on", "position": 0},
                    {"name": "proxy_pass", "value": "http://example.com", "position": 0},
                ]
            ),
        )

    with defaults.connect() as conn:
        conf = ConfBuilder(Repo(conn)).build_conf().conf

    assert conf.count("proxy_pass ") == 1
    assert "proxy_pass $scheme://$http_host$request_uri;" in conf
    assert "proxy_read_timeout 120s;" in conf
    assert "proxy_read_timeout 60s;" not in conf
    assert conf.count("proxy_buffering") == 1
    assert "proxy_buffering on;" in conf


def test_forward_expanded_params_are_authoritative(defaults) -> None:  # noqa: ANN001
    """带展开标记的参数表按原样生成，不再自动补齐被删掉的默认指令。"""
    with defaults.connect() as conn:
        _insert_forward(
            conn,
            forward_param_json=json.dumps(
                [
                    {"name": "proxy_set_header", "value": "Host $host", "position": 0},
                    {"name": "proxy_read_timeout", "value": "45s", "position": 0},
                    {"name": "__params_expanded__", "value": "1", "position": 0},
                ]
            ),
        )

    with defaults.connect() as conn:
        conf = ConfBuilder(Repo(conn)).build_conf().conf

    assert "proxy_set_header Host $host;" in conf
    assert "proxy_read_timeout 45s;" in conf
    assert "X-Real-IP" not in conf
    assert "proxy_buffering" not in conf
    assert "proxy_next_upstream" not in conf
    assert "__params_expanded__" not in conf
    assert "proxy_pass $scheme://$http_host$request_uri;" in conf


def test_forward_multiple_locations(defaults) -> None:  # noqa: ANN001
    """location_json 支持多条路径，每条有自己的 proxy_pass 和参数。"""
    locations = [
        {
            "path": "/",
            "proxyPass": "$scheme://$http_host$request_uri",
            "params": [
                {"name": "proxy_set_header", "value": "Host $host", "position": 0},
                {"name": "proxy_read_timeout", "value": "90s", "position": 0},
            ],
        },
        {
            "path": "/api/",
            "proxyPass": "https://backend.example.com",
            "params": [
                {"name": "proxy_buffering", "value": "on", "position": 0},
            ],
        },
    ]
    with defaults.connect() as conn:
        _insert_forward(conn, location_json=json.dumps(locations))

    with defaults.connect() as conn:
        conf = ConfBuilder(Repo(conn)).build_conf().conf

    assert conf.count("location / {") == 1
    assert conf.count("location /api/ {") == 1
    assert "proxy_pass $scheme://$http_host$request_uri;" in conf
    assert "proxy_pass https://backend.example.com;" in conf
    assert "proxy_read_timeout 90s;" in conf
    assert "proxy_buffering on;" in conf


def test_forward_location_payload_validation() -> None:
    base = {"listen": "3128", "resolver": "8.8.8.8"}
    with pytest.raises(forward_service.ForwardError):
        forward_service.normalize(
            {**base, "locationJson": json.dumps([{"path": "/a", "proxyPass": "$scheme://$http_host$request_uri"}, {"path": "/a", "proxyPass": "$scheme://$http_host$request_uri"}])}
        )
    with pytest.raises(forward_service.ForwardError):
        forward_service.normalize(
            {**base, "locationJson": json.dumps([{"path": "nope", "proxyPass": "$scheme://$http_host$request_uri"}])}
        )


def test_forward_normalize_cleans_params() -> None:
    payload = forward_service.normalize(
        {
            "name": "参数代理",
            "listen": "3128",
            "forwardParamJson": json.dumps(
                [
                    {"name": "proxy_set_header", "value": " X-Test 1 ", "position": "1"},
                    {"name": "", "value": "ignored"},
                ]
            ),
        }
    )
    assert json.loads(payload["forward_param_json"]) == [
        {"name": "proxy_set_header", "value": "X-Test 1", "position": 1}
    ]


def test_forward_name_is_optional() -> None:
    """名称只是标签：留空时自动用监听地址命名。"""
    payload = forward_service.normalize({"listen": "0.0.0.0:3128", "resolver": "8.8.8.8"})
    assert payload["name"] == "正向代理 0.0.0.0:3128"
    assert payload["listen"] == "0.0.0.0:3128"


def test_forward_normalize_rejects_bad_param_name() -> None:
    with pytest.raises(forward_service.ForwardError):
        forward_service.normalize(
            {
                "name": "x",
                "listen": "3128",
                "forwardParamJson": json.dumps([{"name": "bad name", "value": "x"}]),
            }
        )


def test_forward_keeps_http_block_without_http_params(defaults) -> None:  # noqa: ANN001
    """只有正向代理时 http 块也必须生成，否则 server 没有合法的父级。"""
    with defaults.connect() as conn:
        dbops.delete_where(conn, T.http, T.http.c.id.is_not(None))
        _insert_forward(conn)

    with defaults.connect() as conn:
        conf = ConfBuilder(Repo(conn)).build_conf().conf

    assert "http {" in conf
    assert f"listen 3128{REUSEPORT};" in conf


# ---------------------------------------------------------------- 服务层
def test_normalize_defaults_and_validation() -> None:
    payload = forward_service.normalize({"name": " 代理 ", "listen": " 3128 ", "resolver": ""})
    assert payload["name"] == "代理"
    assert payload["listen"] == "3128"
    assert payload["resolver"] == "223.5.5.5 8.8.8.8"
    assert payload["enable"] == "true"
    assert payload["deny_allow"] == "0"
    assert payload["resolver_valid"] == "30"
    assert payload["resolver_ipv6_off"] == "true"
    assert payload["connect_enable"] == "false"
    assert "id" not in payload

    with pytest.raises(forward_service.ForwardError):
        forward_service.normalize({"name": "x", "listen": "70000"})
    with pytest.raises(forward_service.ForwardError):
        forward_service.normalize({"name": "x", "listen": "3128", "resolver": "8.8.8.8; rm -rf /"})
    with pytest.raises(forward_service.ForwardError):
        forward_service.normalize({"name": "x", "listen": "3128", "deny_allow": "1"})


def test_preview_does_not_write(defaults) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        preview = forward_service.preview(
            conn, {"name": "预 览", "listen": "0.0.0.0:3128", "resolver": "223.5.5.5"}
        )
        rows = forward_service.list_all(conn)

    assert rows == []
    assert f"listen 0.0.0.0:3128{REUSEPORT};" in preview["conf"]
    assert preview["decompose"] is False


def test_forward_preview_file_name_uses_listen(defaults) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        settings_service.set_value(conn, "decompose", "true")

    with defaults.connect() as conn:
        preview = forward_service.preview(
            conn, {"name": "名称不进文件名", "listen": "0.0.0.0:3128", "resolver": "223.5.5.5"}
        )

    assert preview["decompose"] is True
    assert preview["fileName"] == "forward.0.0.0.0_3128.conf"


def test_forward_preview_tolerates_incomplete_acl(auth_client) -> None:  # noqa: ANN001
    """访问控制刚开启、还没选名单时预览不能整段报错消失；选好名单后再出现 include。"""
    client = auth_client
    base = {"name": "预览代理", "listen": "3128", "resolver": "223.5.5.5"}

    preview = client.post(
        "/adminPage/forward/preview",
        data={"forwardJson": json.dumps({**base, "denyAllow": 1, "denyId": ""})},
    ).json()
    assert preview["success"] is True, preview
    assert "include conf.d/acl." not in preview["obj"]["conf"]

    # 黑白名单只选了一半时同样先按未启用预览
    partial = client.post(
        "/adminPage/forward/preview",
        data={"forwardJson": json.dumps({**base, "denyAllow": 3, "allowId": ""})},
    ).json()
    assert partial["success"] is True, partial
    assert "include conf.d/acl." not in partial["obj"]["conf"]

    created = client.post(
        "/api/denyAllow/insertOrUpdate",
        data={"name": "预览黑名单", "ip": "203.0.113.0/24"},
    ).json()
    assert created["success"] is True
    rows = client.post("/api/denyAllow/getList").json()["obj"]
    deny_id = next(row["id"] for row in rows if row["name"] == "预览黑名单")

    selected = client.post(
        "/adminPage/forward/preview",
        data={"forwardJson": json.dumps({**base, "denyAllow": 1, "denyId": deny_id})},
    ).json()
    assert selected["success"] is True, selected
    assert f"include conf.d/acl.deny.{deny_id}.conf;" in selected["obj"]["conf"]


# ---------------------------------------------------------------- 接口
def test_forward_crud_api(auth_client) -> None:  # noqa: ANN001
    assert auth_client.post("/api/forward/getList").json()["obj"] == []

    created = auth_client.post(
        "/adminPage/forward/addOver",
        data={"name": "代理A", "listen": "0.0.0.0:3128", "resolver": "223.5.5.5 8.8.8.8"},
    ).json()
    assert created["success"] is True

    rows = auth_client.post("/api/forward/getList").json()["obj"]
    assert len(rows) == 1
    row = rows[0]
    assert row["name"] == "代理A"
    assert row["listen"] == "0.0.0.0:3128"
    assert row["enable"] is True
    assert row["denyAllow"] == 0
    assert row["resolverIpv6Off"] is True
    assert row["reuseport"] is True
    assert row["connectEnable"] is False

    # 编辑弹窗打开时走 detail 接口
    detail = auth_client.post("/adminPage/forward/detail", data={"id": row["id"]}).json()
    assert detail["success"] is True
    assert detail["obj"]["name"] == "代理A"
    assert detail["obj"]["listen"] == "0.0.0.0:3128"

    # 重复监听端口应被拒绝
    duplicate = auth_client.post(
        "/adminPage/forward/addOver",
        data={"name": "代理B", "listen": "0.0.0.0:3128", "resolver": "8.8.8.8"},
    ).json()
    assert duplicate["success"] is False

    preview = auth_client.post(
        "/adminPage/forward/preview", data={"forwardJson": json.dumps(row)}
    ).json()
    assert preview["success"] is True
    assert "proxy_pass $scheme://$http_host$request_uri;" in preview["obj"]["conf"]

    # 自定义参数随详情返回，并进入预览配置
    updated = dict(row)
    updated["forwardParamJson"] = json.dumps(
        [{"name": "proxy_read_timeout", "value": "120s", "position": 0}]
    )
    saved = auth_client.post("/adminPage/forward/addOver", data=updated).json()
    assert saved["success"] is True
    detail = auth_client.post("/adminPage/forward/detail", data={"id": row["id"]}).json()
    assert "proxy_read_timeout" in detail["obj"]["forwardParamJson"]
    preview = auth_client.post(
        "/adminPage/forward/preview", data={"forwardJson": json.dumps(detail["obj"])}
    ).json()
    assert "proxy_read_timeout 120s;" in preview["obj"]["conf"]

    disabled = auth_client.post(
        "/adminPage/forward/setEnable", data={"id": row["id"], "enable": "false"}
    ).json()
    assert disabled["success"] is True
    rows = auth_client.post("/api/forward/getList").json()["obj"]
    assert rows[0]["enable"] is False

    deleted = auth_client.post("/api/forward/del", data={"id": row["id"]}).json()
    assert deleted["success"] is True
    assert auth_client.post("/api/forward/getList").json()["obj"] == []


def test_forward_api_rejects_bad_fields(auth_client) -> None:  # noqa: ANN001
    bad_listen = auth_client.post(
        "/adminPage/forward/addOver", data={"name": "x", "listen": "not-a-port"}
    ).json()
    assert bad_listen["success"] is False
    assert "端口" in bad_listen["msg"]

    bad_resolver = auth_client.post(
        "/adminPage/forward/addOver", data={"name": "x", "listen": "3128", "resolver": "8.8.8.8 {}"}
    ).json()
    assert bad_resolver["success"] is False

    missing_acl = auth_client.post(
        "/adminPage/forward/addOver",
        data={"name": "x", "listen": "3129", "resolver": "8.8.8.8", "denyAllow": "1"},
    ).json()
    assert missing_acl["success"] is False
    assert "黑名单" in missing_acl["msg"]


def test_forward_page_api_supports_search_and_pagination(auth_client) -> None:  # noqa: ANN001
    for index in range(3):
        created = auth_client.post(
            "/adminPage/forward/addOver",
            data={
                "name": f"代理{index}",
                "listen": str(3200 + index),
                "resolver": "223.5.5.5",
                "descr": "office" if index == 1 else "other",
            },
        ).json()
        assert created["success"] is True

    first = auth_client.post(
        "/api/forward/getPage", data={"current": 1, "limit": 2}
    ).json()["obj"]
    assert first["count"] == 3
    assert first["curr"] == 1
    assert first["limit"] == 2
    assert len(first["records"]) == 2

    second = auth_client.post(
        "/api/forward/getPage", data={"current": 2, "limit": 2}
    ).json()["obj"]
    assert len(second["records"]) == 1

    searched = auth_client.post(
        "/api/forward/getPage", data={"current": 1, "limit": 10, "keywords": "office"}
    ).json()["obj"]
    assert searched["count"] == 1
    assert searched["records"][0]["name"] == "代理1"


# ---------------------------------------------------------------- 备份 / 导出
def test_export_includes_forward(auth_client) -> None:  # noqa: ANN001
    auth_client.post(
        "/adminPage/forward/addOver",
        data={"name": "导出代理", "listen": "3130", "resolver": "223.5.5.5"},
    )
    created = auth_client.post("/adminPage/backup/db/create", data={"descr": "导出测试"}).json()
    backup_id = created["obj"]["id"]
    payload = auth_client.post("/adminPage/backup/db/download", data={"id": backup_id}).json()
    assert [row["name"] for row in payload["forward"]] == ["导出代理"]
