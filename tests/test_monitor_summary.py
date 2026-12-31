"""概览页聚合接口：结构、权限、统计与只读行为。"""

from __future__ import annotations

import time
from datetime import datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select

from app import tables as T
from app.services import monitor as monitor_service
from app.services import operation as operation_service


def _stamp(days_ago: float = 0) -> str:
    return (datetime.now() - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")


def test_monitor_summary_requires_login(client: TestClient) -> None:
    response = client.post("/adminPage/monitor/summary").json()
    assert response["success"] is False
    assert response["status"] == "401"


def test_monitor_summary_shape(auth_client: TestClient) -> None:
    client = auth_client
    with client.app.state.db.connect() as conn:
        before = conn.execute(select(func.count()).select_from(T.operation_log)).scalar_one()
    response = client.post("/adminPage/monitor/summary").json()
    assert response["success"] is True
    data = response["obj"]
    assert {"load", "nginx", "disk", "certs", "backups", "assets", "alerts"} <= set(data)

    assert data["load"]["cpuRatio"].endswith("%")
    assert data["load"]["memRatio"].endswith("%")
    assert isinstance(data["nginx"]["running"], bool)
    assert "pid" in data["nginx"] and "version" in data["nginx"]
    assert data["disk"]["totalBytes"] >= 0
    assert data["disk"]["dataBytes"] >= 0
    assert {"total", "expiring7", "expiring30", "expired"} <= set(data["certs"])
    assert {"nginxLastTime", "dbLastTime", "nginxCount", "dbCount"} <= set(data["backups"])
    assert {
        "reverseProxy",
        "forwardProxy",
        "layer4Proxy",
        "upstream",
        "www",
        "cert",
        "template",
        "access",
    } <= set(data["assets"])
    assert isinstance(data["alerts"], list)
    levels = {"danger": 0, "warning": 1, "info": 2}
    ranks = [levels.get(item["level"], 9) for item in data["alerts"]]
    assert ranks == sorted(ranks)

    # 轮询接口不写操作记录
    assert operation_service.should_record("/adminPage/monitor/summary") is False
    with client.app.state.db.connect() as conn:
        count = conn.execute(select(func.count()).select_from(T.operation_log)).scalar_one()
    assert count == before


def test_monitor_summary_stats_and_alerts(auth_client: TestClient) -> None:
    client = auth_client
    now_ms = int(time.time() * 1000)
    day_ms = 24 * 60 * 60 * 1000
    with client.app.state.db.connect() as conn:
        cert_rows = [
            {"id": "c-expired", "end_time": str(now_ms - day_ms), "type": "1"},
            {"id": "c-7", "end_time": str(now_ms + 3 * day_ms), "type": "1"},
            {"id": "c-30", "end_time": str(now_ms + 20 * day_ms), "type": "1"},
            {"id": "c-normal", "end_time": str(now_ms + 60 * day_ms), "type": "1"},
        ]
        for row in cert_rows:
            conn.execute(insert(T.cert).values(**row))
        conn.execute(insert(T.bak).values(id="bak-recent", time=_stamp(1), descr="recent"))
        conn.execute(insert(T.db_bak).values(id="db-old", time=_stamp(10), descr="old"))
        conn.execute(
            insert(T.operation_log).values(
                id="op-fail",
                time=_stamp(0),
                admin_name="admin",
                method="POST",
                path="/adminPage/server/addOver",
                module="反向代理",
                action="保存",
                result="失败",
                status="500",
                message="boom",
            )
        )

    data = client.post("/adminPage/monitor/summary").json()["obj"]
    assert data["certs"] == {"total": 4, "expiring7": 1, "expiring30": 1, "expired": 1}
    assert data["backups"]["nginxCount"] == 1
    assert data["backups"]["dbCount"] == 1
    assert data["backups"]["dbLastTime"].startswith((datetime.now() - timedelta(days=10)).strftime("%Y-%m-%d"))

    titles = [item["title"] for item in data["alerts"]]
    assert "1 张证书已过期" in titles
    assert "1 张证书将在 7 天内到期" in titles
    assert "数据库备份已超过 7 天" in titles
    assert "最近 24 小时有 1 条操作失败" in titles
    assert "线上配置备份已超过 7 天" not in titles
    assert all(item["level"] in {"danger", "warning", "info"} for item in data["alerts"])


def test_monitor_cache_reuses_slow_stats() -> None:
    cache = monitor_service.MonitorCache(ttl=60)
    cache.set("key", {"value": 1})
    assert cache.get("key") == {"value": 1}
    cache.clear()
    assert cache.get("key") is monitor_service._MISSING

    expiring = monitor_service.MonitorCache(ttl=0.01)
    expiring.set("key", {"value": 1})
    time.sleep(0.02)
    assert expiring.get("key") is monitor_service._MISSING


def test_monitor_asset_stats(auth_client: TestClient) -> None:
    """资产统计覆盖代理分类、负载均衡节点与访问控制名单，并且不受慢数据缓存影响。"""
    client = auth_client

    def add(table, rows: list[dict]) -> None:  # noqa: ANN001
        for row in rows:
            conn.execute(insert(table).values(**row))

    with client.app.state.db.connect() as conn:
        add(
            T.server,
            [
                {"id": "rev-on", "proxy_type": "0", "enable": "true"},
                {"id": "rev-off", "proxy_type": "0", "enable": "false"},
                # 历史数据缺少 proxy_type / enable 时按反向代理且启用处理
                {"id": "rev-legacy"},
                {"id": "l4-tcp", "proxy_type": "1", "enable": "1"},
                {"id": "l4-udp", "proxy_type": "2", "enable": "0"},
            ],
        )
        add(
            T.forward,
            [
                {"id": "fw-on", "enable": "true"},
                {"id": "fw-off", "enable": "off"},
            ],
        )
        add(
            T.upstream,
            [
                {"id": "up-http", "proxy_type": "0", "enable": "true"},
                {"id": "up-http-off", "proxy_type": "0", "enable": "false"},
                {"id": "up-stream", "proxy_type": "1", "enable": "true"},
            ],
        )
        add(
            T.upstream_server,
            [
                {"id": "node-1", "upstream_id": "up-http", "server": "10.0.0.1", "port": "8080"},
                {"id": "node-2", "upstream_id": "up-http", "server": "10.0.0.2", "port": "8080"},
                {"id": "node-3", "upstream_id": "up-http-off", "server": "10.0.0.3", "port": "8080"},
                {"id": "node-4", "upstream_id": "up-stream", "server": "10.0.0.4", "port": "9000"},
            ],
        )
        add(
            T.www,
            [
                {"id": "www-1", "dir": "/srv/site-a"},
                {"id": "www-2", "dir": "/srv/site-b"},
            ],
        )
        add(
            T.cert,
            [
                {"id": "cert-1", "auto_renew": "1"},
                {"id": "cert-2", "auto_renew": "0"},
            ],
        )
        add(
            T.template,
            [
                {"id": "tpl-1", "name": "代理头", "def": "location"},
                {"id": "tpl-2", "name": "安全头", "def": "server"},
            ],
        )
        add(
            T.deny_allow,
            [
                {"id": "ip-1", "name": "办公网", "ip": "10.0.0.0/8"},
                {"id": "ip-2", "name": "恶意 IP", "ip": "1.2.3.4"},
            ],
        )
        add(
            T.password,
            [
                {"id": "user-1", "name": "admin", "pass": "p1"},
                {"id": "user-2", "name": "ops", "pass": "p2"},
                {"id": "user-3", "name": "guest", "pass": "p3"},
            ],
        )

    data = client.post("/adminPage/monitor/summary").json()["obj"]
    assert data["assets"] == {
        "reverseProxy": {"total": 3, "enabled": 2},
        "forwardProxy": {"total": 2, "enabled": 1},
        "layer4Proxy": {"total": 2, "enabled": 1},
        "upstream": {"total": 3, "enabled": 2, "http": 2, "stream": 1, "nodes": 4},
        "www": {"total": 2},
        "cert": {"total": 2, "autoRenew": 1},
        "template": {"total": 2},
        "access": {"total": 5, "ipLists": 2, "users": 3},
    }

    # 保存新代理后再次拉取概况，即使慢数据仍在缓存，资产数量也要立即更新
    with client.app.state.db.connect() as conn:
        add(T.server, [{"id": "rev-new", "proxy_type": "0", "enable": "true"}])
    data = client.post("/adminPage/monitor/summary").json()["obj"]
    assert data["assets"]["reverseProxy"] == {"total": 4, "enabled": 3}
