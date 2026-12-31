from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.nginx.importer import parse_params


def test_basic_import_keeps_events_and_ignores_http() -> None:
    result = parse_params(
        """
        worker_processes auto;
        events {
            worker_connections 1024;
        }
        http {
            gzip on;
        }
        """,
        "basic",
    )
    rows = {row["name"]: row["value"] for row in result["rows"]}
    assert rows["worker_processes"] == "auto"
    assert rows["events"].startswith("{")
    assert "worker_connections 1024;" in rows["events"]
    assert "gzip" not in rows


def test_http_import_unwraps_block_and_keeps_map_blocks() -> None:
    result = parse_params(
        """
        http {
            include mime.types;
            map $host $name { default a; }
            map $uri $kind { default b; }
        }
        """,
        "http",
    )
    names = [row["name"] for row in result["rows"]]
    assert names == ["include", "map $host $name", "map $uri $kind"]
    assert result["rows"][0]["value"] == "mime.types"
    assert result["rows"][1]["value"].startswith("{")
    assert result["rows"][2]["value"].startswith("{")
    assert result["warnings"] == []


def test_basic_rejects_http_only_block() -> None:
    with pytest.raises(ValueError, match="http/stream"):
        parse_params("map $host $name { default a; }", "basic")


def test_map_quoted_key_and_value_keep_quotes() -> None:
    result = parse_params(
        'map $http_forwarded $proxy_add_forwarded {\n'
        '    "~^([0-9.]+)$" "$http_forwarded, $proxy_forwarded_elem";\n'
        '    default "$proxy_forwarded_elem";\n'
        "}",
        "http",
    )
    value = result["rows"][0]["value"]
    assert '"~^([0-9.]+)$"' in value
    assert '"$http_forwarded, $proxy_forwarded_elem"' in value
    assert '"$proxy_forwarded_elem"' in value


def test_map_empty_quoted_key_is_not_dropped() -> None:
    result = parse_params(
        "map $http_upgrade $connection_upgrade {\n"
        "    default upgrade;\n"
        '    ""      close;\n'
        "}",
        "http",
    )
    value = result["rows"][0]["value"]
    assert '"" close;' in value
    assert "close;" in value


def test_empty_quoted_value_is_not_treated_as_missing() -> None:
    result = parse_params("add_header X-Accel-Expires \"\";", "http")
    assert result["rows"] == [{"name": "add_header", "value": 'X-Accel-Expires ""'}]
    assert result["warnings"] == []


def test_template_import_keeps_block_as_raw() -> None:
    result = parse_params("gzip on;\nlocation / {\n    proxy_pass http://a;\n}", "template")
    assert result["rows"][0] == {"name": "gzip", "value": "on"}
    assert result["rows"][1]["name"] == "__raw__"
    assert "location /" in result["rows"][1]["value"]


def test_empty_import_rejected() -> None:
    with pytest.raises(ValueError):
        parse_params("  \n", "basic")


def test_multiple_http_raw_blocks_are_emitted_in_order(auth_client: TestClient) -> None:
    maps = [
        "map $host $first {\n    default a;\n}",
        "map $uri $second {\n    default b;\n}",
    ]
    for index, text in enumerate(maps):
        response = auth_client.post(
            "/api/basic/insertOrUpdateHttp",
            data={"name": "__raw__", "value": text, "enable": "true", "seq": str(index)},
        ).json()
        assert response["success"] is True

    conf = auth_client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "map $host $first" in conf
    assert "map $uri $second" in conf
    assert conf.index("map $host $first") < conf.index("map $uri $second")


def test_structured_map_blocks_from_import_are_emitted(auth_client: TestClient) -> None:
    parsed = parse_params(
        """
        http {
            map $host $first { default a; }
            map $uri $second { default b; }
        }
        """,
        "http",
    )
    for index, row in enumerate(parsed["rows"]):
        response = auth_client.post(
            "/api/basic/insertOrUpdateHttp",
            data={
                "name": row["name"],
                "value": row["value"],
                "enable": "true",
                "seq": str(index),
            },
        ).json()
        assert response["success"] is True

    conf = auth_client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "map $host $first {" in conf
    assert "map $uri $second {" in conf
    assert "map $host $first {\n" in conf
    assert conf.index("map $host $first") < conf.index("map $uri $second")
    # 块结束不能带分号
    assert "map $host $first {\n    default a;\n};" not in conf
