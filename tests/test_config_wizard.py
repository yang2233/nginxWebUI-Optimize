"""建议配置向导后端：同名合并、add_header 追加、重复值跳过。"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient


def _apply(client: TestClient, kind: str, rows: list[dict]) -> dict:
    return client.post(
        "/api/basic/applyPreset",
        data={"kind": kind, "rows": json.dumps(rows, ensure_ascii=False)},
    ).json()


def _rows(client: TestClient, kind: str) -> list[dict]:
    return client.post(f"/api/basic/get{kind.title() if kind != 'http' else 'Http'}").json()["obj"]


def test_apply_preset_merges_and_skips(auth_client: TestClient) -> None:
    client = auth_client
    result = _apply(
        client,
        "basic",
        [
            {"name": "worker_processes", "value": "auto"},
            {"name": "worker_shutdown_timeout", "value": "30s"},
            {"name": "events", "value": "{\n  worker_connections 2048;\n}"},
        ],
    )
    assert result["success"] is True
    # 首次启动不预填全局参数，这里三条都是新增
    assert result["obj"] == {"created": 3, "updated": 0, "skipped": 0}

    rows = {row["name"]: row for row in _rows(client, "basic")}
    assert rows["worker_processes"]["value"] == "auto"
    assert rows["worker_shutdown_timeout"]["value"] == "30s"
    assert "worker_connections 2048" in rows["events"]["value"]

    again = _apply(
        client,
        "basic",
        [
            {"name": "worker_processes", "value": "auto"},
            {"name": "worker_shutdown_timeout", "value": "30s"},
            {"name": "events", "value": "{\n  worker_connections 2048;\n}"},
        ],
    )
    assert again["obj"] == {"created": 0, "updated": 0, "skipped": 3}


def test_apply_preset_stream(auth_client: TestClient) -> None:
    client = auth_client
    first = _apply(
        client,
        "stream",
        [
            {"name": "proxy_timeout", "value": "10m"},
            {"name": "tcp_nodelay", "value": "on"},
        ],
    )
    assert first["success"] is True
    assert first["obj"] == {"created": 2, "updated": 0, "skipped": 0}

    rows = {row["name"]: row["value"] for row in _rows(client, "stream")}
    assert rows["proxy_timeout"] == "10m"
    assert rows["tcp_nodelay"] == "on"

    updated = _apply(
        client,
        "stream",
        [
            {"name": "proxy_timeout", "value": "30m"},
            {"name": "tcp_nodelay", "value": "on"},
        ],
    )
    assert updated["obj"] == {"created": 0, "updated": 1, "skipped": 1}
    rows = {row["name"]: row["value"] for row in _rows(client, "stream")}
    assert rows["proxy_timeout"] == "30m"


def test_apply_preset_adds_repeatable_add_header(auth_client: TestClient) -> None:
    client = auth_client
    first = _apply(
        client,
        "http",
        [
            {"name": "add_header", "value": "X-Frame-Options SAMEORIGIN always"},
            {"name": "add_header", "value": "X-Content-Type-Options nosniff always"},
        ],
    )
    assert first["success"] is True
    assert first["obj"]["created"] == 2

    second = _apply(
        client,
        "http",
        [
            {"name": "add_header", "value": "X-Frame-Options SAMEORIGIN always"},
            {"name": "add_header", "value": "Referrer-Policy no-referrer always"},
        ],
    )
    assert second["obj"] == {"created": 1, "updated": 0, "skipped": 1}

    headers = [row for row in _rows(client, "http") if row["name"] == "add_header"]
    values = {row["value"] for row in headers}
    assert "X-Frame-Options SAMEORIGIN always" in values
    assert "Referrer-Policy no-referrer always" in values


def test_apply_preset_validation_and_unknown_kind(auth_client: TestClient) -> None:
    client = auth_client
    invalid = _apply(client, "basic", [{"name": "", "value": "x"}])
    assert invalid["success"] is False
    assert "空" in invalid["msg"]

    bad_kind = client.post(
        "/api/basic/applyPreset",
        data={"kind": "unknown", "rows": "[]"},
    ).json()
    assert bad_kind["success"] is False
