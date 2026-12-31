"""负载均衡配置预览：与保存后的生成结果逐字一致，且不写库、不落地。"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import tables as T
from app.db import Database
from app.nginx.builder import ConfBuilder
from app.repo import Repo
from app.services import upstream as upstream_service

from .conftest import insert_rows

UPSTREAM = {
    "name": "app_upstream",
    "descr": "主应用集群",
    "proxyType": 0,
    "tactics": "least_conn",
}
SERVERS = [
    {"server": "10.0.0.11", "port": 8080, "weight": 1, "status": "none", "enable": 1},
    {
        "server": "10.0.0.12",
        "port": 8080,
        "weight": 2,
        "failTimeout": 30,
        "maxFails": 3,
        "maxConns": 200,
        "status": "none",
        "enable": 1,
    },
    {"server": "10.0.0.13", "port": 8080, "status": "backup", "enable": 1},
    {"server": "10.0.0.14", "port": 8080, "weight": 1, "status": "none", "enable": 0},
]
PARAMS = [
    {"name": "zone", "value": "app_upstream 64k", "position": 1},
    {"name": "keepalive", "value": "32", "position": 0},
]


def _payload(upstream: dict | None = None, servers: list | None = None, params: list | None = None) -> dict:
    return {
        "upstreamJson": json.dumps(UPSTREAM if upstream is None else upstream),
        "upstreamServerJson": json.dumps(SERVERS if servers is None else servers),
        "upstreamParamJson": json.dumps(PARAMS if params is None else params),
    }


def _preview(client: TestClient, **overrides) -> dict:
    result = client.post("/adminPage/upstream/preview", data=_payload(**overrides)).json()
    assert result["success"] is True
    return result["obj"]


def _extract_block(conf: str, header: str) -> str:
    """从整份 nginx.conf 里抠出指定块并按其起始缩进去缩进。"""
    lines = conf.split("\n")
    start = next(i for i, line in enumerate(lines) if line.strip() == header)
    indent = len(lines[start]) - len(lines[start].lstrip())
    out = []
    for line in lines[start:]:
        out.append(line[indent:])
        if line.strip() == "}" and len(line) - len(line.lstrip()) == indent:
            break
    return "\n".join(out)


def test_upstream_preview_matches_saved_output(defaults: Database) -> None:
    """预览与 addOver 保存后整份配置里的 upstream 块逐字一致。"""
    with defaults.connect() as conn:
        before = {
            table.name: conn.execute(select(func.count()).select_from(table)).scalar_one()
            for table in (T.upstream, T.upstream_server, T.param)
        }
        preview = upstream_service.preview(conn, UPSTREAM, json.dumps(SERVERS), json.dumps(PARAMS))
        after = {
            table.name: conn.execute(select(func.count()).select_from(table)).scalar_one()
            for table in (T.upstream, T.upstream_server, T.param)
        }
        assert before == after, "预览不应写库"

        upstream_service.save(conn, UPSTREAM, json.dumps(SERVERS), json.dumps(PARAMS))
        full = ConfBuilder(Repo(conn)).build_conf(decompose=False).conf

    block = _extract_block(full, "upstream app_upstream {")
    assert preview["conf"].rstrip() == block.rstrip()
    assert preview["decompose"] is False
    assert preview["fileName"] == "nginx.conf"


def test_upstream_preview_position_and_enable(auth_client: TestClient) -> None:
    conf = _preview(auth_client)["conf"]
    assert "least_conn;" in conf
    assert "# 主应用集群" in conf
    # 前置参数在节点之前，追加参数在节点之后
    assert conf.index("zone app_upstream 64k;") < conf.index("server 10.0.0.11:8080")
    assert conf.index("keepalive 32;") > conf.index("server 10.0.0.13:8080")
    # 停用节点不写入
    assert "10.0.0.14" not in conf
    # 节点参数顺序与 build_node_str 一致
    assert "server 10.0.0.12:8080 weight=2 fail_timeout=30s max_fails=3 max_conns=200;" in conf
    assert "server 10.0.0.13:8080 backup;" in conf


def test_upstream_preview_status_suffix_ipv6(auth_client: TestClient) -> None:
    servers = [
        {"server": "2001:db8::1", "port": 8080, "weight": 3, "status": "down", "param": "resolve", "enable": 1},
    ]
    conf = _preview(auth_client, servers=servers, params=[])["conf"]
    assert "server [2001:db8::1]:8080 weight=3 down resolve;" in conf


def test_upstream_preview_tcp_stream(auth_client: TestClient) -> None:
    upstream = {**UPSTREAM, "proxyType": 1, "tactics": "ip_hash"}
    conf = _preview(auth_client, upstream=upstream)["conf"]
    # TCP/UDP 型策略置空（与 save 语义一致），参数统一追加在节点之后
    assert "ip_hash" not in conf
    assert conf.index("zone app_upstream 64k;") > conf.index("server 10.0.0.13:8080")
    assert conf.index("keepalive 32;") > conf.index("server 10.0.0.13:8080")


def test_upstream_preview_decompose(defaults: Database) -> None:
    with defaults.connect() as conn:
        insert_rows(conn, T.setting, [{"id": "set-decompose", "key": "decompose", "value": "true"}])
        preview = upstream_service.preview(conn, UPSTREAM, json.dumps(SERVERS), json.dumps(PARAMS))

    assert preview["decompose"] is True
    assert preview["fileName"] == "upstreams.app_upstream.conf"
    assert preview["include"] == "conf.d/upstreams.app_upstream.conf"
    assert preview["main"] == "include conf.d/upstreams.app_upstream.conf;"
    assert preview["conf"].startswith("upstream app_upstream {")
    assert len(preview["files"]) == 1


def test_upstream_preview_tolerates_incomplete(auth_client: TestClient) -> None:
    upstream = {**UPSTREAM, "name": ""}
    servers = [
        {"server": "", "port": 8080, "enable": 1},
        {"server": "10.0.0.21", "port": "", "enable": 1},
        {"server": "10.0.0.22", "port": 9090, "weight": "", "maxConns": "", "param": "", "enable": 1},
    ]
    conf = _preview(auth_client, upstream=upstream, servers=servers, params=[])["conf"]
    assert conf.startswith("upstream upstream_name {")
    assert "10.0.0.21" not in conf
    assert "server 10.0.0.22:9090;" in conf
    assert "weight=" not in conf
    assert "max_conns=" not in conf


def test_upstream_preview_does_not_enforce_save_rules(auth_client: TestClient) -> None:
    """预览宽松：只有 backup 节点也能生成预览（保存时才拦截）。"""
    servers = [{"server": "10.0.0.31", "port": 8080, "status": "backup", "enable": 1}]
    conf = _preview(auth_client, servers=servers, params=[])["conf"]
    assert "server 10.0.0.31:8080 backup;" in conf


def test_upstream_preview_includes_template_params(defaults: Database) -> None:
    """def=upstream 的模板参数自动展开，预览与保存输出都包含。"""
    with defaults.connect() as conn:
        insert_rows(
            conn,
            T.template,
            [{"id": "tpl-up", "name": "上游默认", "def": "upstream"}],
        )
        insert_rows(
            conn,
            T.param,
            [{"id": "tpl-up-p1", "template_id": "tpl-up", "name": "keepalive", "value": "16", "position": "0"}],
        )
        preview = upstream_service.preview(conn, UPSTREAM, json.dumps(SERVERS), "[]")
        upstream_service.save(conn, UPSTREAM, json.dumps(SERVERS), "[]")
        full = ConfBuilder(Repo(conn)).build_conf(decompose=False).conf

    assert "keepalive 16;" in preview["conf"]
    block = _extract_block(full, "upstream app_upstream {")
    assert preview["conf"].rstrip() == block.rstrip()


def test_upstream_preview_no_db_writes_via_api(auth_client: TestClient) -> None:
    _preview(auth_client)
    page = auth_client.post(
        "/api/upstream/getPage", data={"current": 1, "limit": 10}
    ).json()
    assert page["success"] is True
    assert page["obj"]["count"] == 0
