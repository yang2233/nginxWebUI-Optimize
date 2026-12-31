"""端口检测的 listen 解析与地址匹配。"""

from __future__ import annotations

import pytest

from app.services import server as server_service
from app.services.server import _host_matches, _parse_listen


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("443", (None, 443)),
        ("80", (None, 80)),
        ("0.0.0.0:80", (None, 80)),
        ("[::]:443", (None, 443)),
        ("127.0.0.1:8080", ("127.0.0.1", 8080)),
        ("[::1]:8443", ("::1", 8443)),
        ("443 ssl http2", (None, 443)),
        ("80 default_server", (None, 80)),
        ("80-90", (None, 80)),
        ("  ", None),
        ("unix:/tmp/nginx.sock", None),
        ("not-a-port", None),
        ("70000", None),
    ],
)
def test_parse_listen(value: str, expected: tuple[str | None, int] | None) -> None:
    assert _parse_listen(value) == expected


@pytest.mark.parametrize(
    ("configured", "actual", "expected"),
    [
        (None, "0.0.0.0", True),
        (None, "127.0.0.1", True),
        ("127.0.0.1", "127.0.0.1", True),
        ("127.0.0.1", "0.0.0.0", True),
        ("127.0.0.1", "::1", False),
        ("[::1]", "::1", True),
        ("::", "192.168.1.10", True),
        ("192.168.1.10", "192.168.1.11", False),
    ],
)
def test_host_matches(configured: str | None, actual: str, expected: bool) -> None:
    assert _host_matches(configured, actual) is expected


def test_test_ports_ignores_nginx_and_reports_other(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server_service, "_listen_targets", lambda _conn: [("443", None, 443)])
    monkeypatch.setattr(
        server_service,
        "_listening_sockets",
        lambda: [("0.0.0.0", 443, 100), ("0.0.0.0", 443, 200)],
    )
    monkeypatch.setattr(
        server_service,
        "_process_snapshot",
        lambda: ({100: "nginx", 200: "python.exe"}, {100}),
    )

    result = server_service.test_ports(None)  # type: ignore[arg-type]

    assert result["checked"] == ["443"]
    assert result["ignored"] == 1
    assert result["occupied"] == [
        {
            "listen": "443",
            "address": "0.0.0.0:443",
            "pid": 200,
            "process": "python.exe",
        }
    ]


def test_test_ports_marks_all_clean_when_no_listener(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server_service, "_listen_targets", lambda _conn: [("80", None, 80)])
    monkeypatch.setattr(server_service, "_listening_sockets", lambda: [])
    monkeypatch.setattr(server_service, "_process_snapshot", lambda: ({}, set()))

    result = server_service.test_ports(None)  # type: ignore[arg-type]

    assert result == {"checked": ["80"], "occupied": [], "ignored": 0}
