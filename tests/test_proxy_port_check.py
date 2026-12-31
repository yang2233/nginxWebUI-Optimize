"""正向代理 / TCP/UDP 代理：监听端口检测。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import dbops
from app import tables as T
from app.services import forward as forward_service
from app.services import server as server_service


def test_port_detection_filters_proxy_types(defaults, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        dbops.insert_row(conn, T.server, {"proxy_type": "0", "listen": "80", "enable": "true"})
        dbops.insert_row(conn, T.server, {"proxy_type": "1", "listen": "9000", "enable": "true"})
        dbops.insert_row(conn, T.server, {"proxy_type": "2", "listen": "15353", "enable": "true"})

    monkeypatch.setattr(server_service, "_listening_sockets", lambda: [("0.0.0.0", 9000, 200)])
    monkeypatch.setattr(server_service, "_udp_listening_sockets", lambda: [("0.0.0.0", 15353, 201)])
    monkeypatch.setattr(server_service, "_process_snapshot", lambda: ({200: "python", 201: "python"}, set()))

    with defaults.connect() as conn:
        result = server_service.test_ports(conn, {"1", "2"})
    assert set(result["checked"]) == {"9000", "15353"}
    assert {item["listen"] for item in result["occupied"]} == {"9000", "15353"}
    assert {item["address"] for item in result["occupied"]} == {"0.0.0.0:9000", "0.0.0.0:15353/udp"}


def test_forward_port_detection(defaults, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        dbops.insert_row(conn, T.forward, {"name": "A", "listen": "3128", "enable": "true", "seq": "1"})
        dbops.insert_row(conn, T.forward, {"name": "B", "listen": "3129", "enable": "true", "seq": "2"})

    monkeypatch.setattr(server_service, "_listening_sockets", lambda: [("0.0.0.0", 3128, 300), ("0.0.0.0", 3129, 301)])
    monkeypatch.setattr(server_service, "_process_snapshot", lambda: ({300: "nginx", 301: "python"}, {300}))

    with defaults.connect() as conn:
        result = forward_service.test_ports(conn)
    assert set(result["checked"]) == {"3128", "3129"}
    assert result["ignored"] == 1
    assert [item["listen"] for item in result["occupied"]] == ["3129"]


def test_udp_port_detection_does_not_match_tcp_listener(defaults, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        dbops.insert_row(conn, T.server, {"proxy_type": "2", "listen": "15353", "enable": "true"})

    monkeypatch.setattr(server_service, "_listening_sockets", lambda: [("0.0.0.0", 15353, 400)])
    monkeypatch.setattr(server_service, "_udp_listening_sockets", lambda: [])
    monkeypatch.setattr(server_service, "_process_snapshot", lambda: ({400: "python"}, set()))

    with defaults.connect() as conn:
        result = server_service.test_ports(conn, {"2"})
    assert result == {"checked": ["15353"], "occupied": [], "ignored": 0}

    monkeypatch.setattr(server_service, "_udp_listening_sockets", lambda: [("0.0.0.0", 15353, 400)])
    with defaults.connect() as conn:
        result = server_service.test_ports(conn, {"2"})
    assert result["occupied"][0]["address"] == "0.0.0.0:15353/udp"


def test_port_detection_api_endpoints(auth_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    client = auth_client
    monkeypatch.setattr(server_service, "_listening_sockets", lambda: [])
    monkeypatch.setattr(server_service, "_process_snapshot", lambda: ({}, set()))
    assert client.post("/adminPage/server/testPort", data={"proxyType": "1,2"}).json()["success"] is True
    assert client.post("/adminPage/forward/testPort").json()["success"] is True
