"""全局参数预览：只生成当前类型已启用的参数片段，不写库、不落地。"""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_basic_params_preview_excludes_disabled(auth_client: TestClient) -> None:
    client = auth_client
    client.post("/api/basic/insertOrUpdateBasic", data={"name": "worker_processes", "value": "auto"})
    client.post(
        "/api/basic/insertOrUpdateBasic",
        data={"name": "worker_rlimit_nofile", "value": "65535", "enable": "false"},
    )

    result = client.post("/api/basic/preview", data={"kind": "basic"}).json()
    assert result["success"] is True, result
    conf = result["obj"]["conf"]
    assert "worker_processes auto;" in conf
    assert "worker_rlimit_nofile" not in conf
    # 基础参数是顶层指令，不应额外包块
    assert not conf.lstrip().startswith("http {")


def test_http_and_stream_preview_include_raw_blocks(auth_client: TestClient) -> None:
    client = auth_client
    client.post("/api/basic/insertOrUpdateHttp", data={"name": "client_max_body_size", "value": "50m"})
    raw = "map $host $backend {\n    default 127.0.0.1;\n}"
    client.post("/api/basic/insertOrUpdateHttp", data={"name": "__raw__", "value": raw})
    client.post(
        "/api/basic/insertOrUpdateHttp",
        data={"name": "server_tokens", "value": "off", "enable": "false"},
    )

    http = client.post("/api/basic/preview", data={"kind": "http"}).json()
    assert http["success"] is True, http
    http_conf = http["obj"]["conf"]
    assert http_conf.lstrip().startswith("http {")
    assert http_conf.rstrip().endswith("}")
    assert "client_max_body_size 50m;" in http_conf
    assert "map $host $backend {" in http_conf
    assert "server_tokens" not in http_conf

    client.post("/api/basic/insertOrUpdateStream", data={"name": "proxy_timeout", "value": "30s"})
    stream = client.post("/api/basic/preview", data={"kind": "stream"}).json()
    assert stream["success"] is True, stream
    stream_conf = stream["obj"]["conf"]
    assert stream_conf.lstrip().startswith("stream {")
    assert "proxy_timeout 30s;" in stream_conf
    # 只预览全局参数，不包含自动生成的 log_format / 代理配置
    assert "log_format nginxwebui_stream" not in stream_conf


def test_preview_does_not_write_and_rejects_unknown_kind(auth_client: TestClient) -> None:
    client = auth_client
    before = client.post("/api/basic/getHttp").json()["obj"]
    client.post("/api/basic/preview", data={"kind": "http"})
    after = client.post("/api/basic/getHttp").json()["obj"]
    assert before == after

    bad = client.post("/api/basic/preview", data={"kind": "unknown"}).json()
    assert bad["success"] is False
    assert "参数类型" in bad["msg"]
