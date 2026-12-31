"""日志 tail / 下载 / 概览。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient


def test_log_crud_and_tail(auth_client: TestClient, tmp_path: Path) -> None:
    client = auth_client
    log_file = tmp_path / "access.log"
    log_file.write_text("line1\nline2\n", encoding="utf-8")

    assert client.post("/adminPage/log/addOver", data={"path": str(log_file)}).json()["success"]
    page = client.post("/adminPage/log/getPage", data={"curr": 1, "limit": 10}).json()["obj"]
    assert page["count"] == 1
    log_id = page["records"][0]["id"]

    # 首次调用返回文件尾部
    first = client.post("/adminPage/log/tailCmd", data={"id": log_id, "guid": "g1"}).json()["obj"]
    assert first == "line1\nline2\n"

    # 追加内容后，同一 guid 只返回增量
    with log_file.open("a", encoding="utf-8") as handle:
        handle.write("line3\n")
    second = client.post("/adminPage/log/tailCmd", data={"id": log_id, "guid": "g1"}).json()["obj"]
    assert second == "line3\n"

    # 没有新增 -> 空串
    assert client.post("/adminPage/log/tailCmd", data={"id": log_id, "guid": "g1"}).json()["obj"] == ""

    # 路径重复 / 目录
    duplicate = client.post("/adminPage/log/addOver", data={"path": str(log_file)}).json()
    assert duplicate["success"] is False
    assert duplicate["msg"] == "该路径已存在"
    directory = client.post("/adminPage/log/addOver", data={"path": str(tmp_path)}).json()
    assert directory["success"] is False
    assert directory["msg"] == "路径非文件"

    # 下载
    download = client.get(f"/adminPage/log/down?id={log_id}")
    assert download.status_code == 200
    assert download.content.replace(b"\r\n", b"\n") == b"line1\nline2\nline3\n"

    assert client.post("/adminPage/log/del", data={"id": log_id}).json()["success"]
    assert client.post("/adminPage/log/getPage", data={"curr": 1, "limit": 10}).json()["obj"]["count"] == 0


def test_log_tail_incremental_and_reset(auth_client: TestClient, tmp_path: Path) -> None:
    client = auth_client
    nginx_dir = tmp_path / "nginx"
    logs = nginx_dir / "logs"
    logs.mkdir(parents=True)
    target = logs / "access.log"
    target.write_text("first\n", encoding="utf-8")

    client.post(
        "/adminPage/conf/saveCmd",
        data={
            "nginxPath": str(nginx_dir / "conf" / "nginx.conf"),
            "nginxExe": str(nginx_dir / "nginx.exe"),
            "nginxDir": str(nginx_dir),
        },
    )

    first = client.post(
        "/adminPage/log/tailPath", data={"path": "access.log", "guid": "tail-test"}
    ).json()["obj"]
    assert first["reset"] is True
    assert first["content"] == "first\n"

    with target.open("a", encoding="utf-8") as handle:
        handle.write("second\n")
    second = client.post(
        "/adminPage/log/tailPath", data={"path": "access.log", "guid": "tail-test"}
    ).json()["obj"]
    assert second["reset"] is False
    assert second["content"] == "second\n"

    target.write_text("rotated\n", encoding="utf-8")
    third = client.post(
        "/adminPage/log/tailPath", data={"path": "access.log", "guid": "tail-test"}
    ).json()["obj"]
    assert third["reset"] is True
    assert third["content"] == "rotated\n"


def test_monitor_load(auth_client: TestClient) -> None:  # noqa: ANN001
    client = auth_client

    info = client.post("/adminPage/monitor/load").json()["obj"]
    assert info["cpuRatio"].endswith("%")
    assert info["memRatio"].endswith("%")
    assert info["cpuCount"] >= 1
    assert info["threadCount"] >= info["cpuCount"]
    assert "B" in info["totalMemorySize"]


def test_about_health(auth_client: TestClient) -> None:
    body = auth_client.get("/adminPage/about/health").json()
    assert body["success"] is True
    assert body["version"] == "1.0"


def test_default_log_files_and_history(auth_client: TestClient, tmp_path: Path) -> None:
    """默认从 nginx 安装目录的 logs/ 读取，并支持历史文件与关键词。"""
    client = auth_client
    nginx_dir = tmp_path / "nginx"
    logs = nginx_dir / "logs"
    logs.mkdir(parents=True)
    (logs / "access.log").write_text(
        '1.1.1.1 - - [26/Oct/2026:10:00:00 +0800] "GET /a HTTP/1.1" 200 1\n'
        '2.2.2.2 - - [26/Oct/2026:10:01:00 +0800] "GET /b HTTP/1.1" 404 2\n',
        encoding="utf-8",
    )
    (logs / "error.log").write_text("2026/10/26 10:02:00 [error] upstream timeout\n", encoding="utf-8")
    (logs / "access.log.1").write_text(
        '3.3.3.3 - - [25/Oct/2026:09:00:00 +0800] "GET /old HTTP/1.1" 200 3\n',
        encoding="utf-8",
    )

    client.post(
        "/adminPage/conf/saveCmd",
        data={
            "nginxPath": str(nginx_dir / "conf" / "nginx.conf"),
            "nginxExe": str(nginx_dir / "nginx.exe"),
            "nginxDir": str(nginx_dir),
        },
    )

    listing = client.post("/adminPage/log/files").json()["obj"]
    assert listing["dir"].replace("\\", "/").endswith("/nginx/logs")
    names = [item["name"] for item in listing["files"]]
    assert names == ["access.log", "access.log.1", "error.log"]

    tail = client.post(
        "/adminPage/log/tailPath", data={"path": "access.log", "guid": "log-guid"}
    ).json()["obj"]
    assert "GET /a" in tail["content"] and "GET /b" in tail["content"]

    history = client.post(
        "/adminPage/log/history",
        data={"path": "access.log", "keyword": "/b", "limit": 50},
    ).json()["obj"]
    assert history["count"] == 1
    assert history["records"][0]["text"].endswith("404 2")

    rotated = client.post(
        "/adminPage/log/history",
        data={"path": "access.log.1", "keyword": "", "limit": 50},
    ).json()["obj"]
    assert rotated["count"] == 1
    assert "GET /old" in rotated["records"][0]["text"]

    assert client.post("/adminPage/log/history", data={"path": "../etc/passwd"}).json()["success"] is False


def test_log_file_sources_and_rotated(auth_client: TestClient, tmp_path: Path) -> None:
    """多条 access 日志按配置标注来源；轮转文件不属于当前日志。"""
    import sqlite3

    client = auth_client
    nginx_dir = tmp_path / "nginx"
    logs = nginx_dir / "logs"
    logs.mkdir(parents=True)
    for name in [
        "access.log",
        "access.log.1",
        "access.log.2.gz",
        "3128_proxy_access.log",
        "3128_proxy_error.log",
        "9000_tcp_access.log",
        "9000_tcp_error.log",
        "9001_udp_access.log",
        "9001_udp_error.log",
    ]:
        (logs / name).write_text("x\n", encoding="utf-8")
    client.post(
        "/adminPage/conf/saveCmd",
        data={
            "nginxPath": str(nginx_dir / "conf" / "nginx.conf"),
            "nginxExe": str(nginx_dir / "nginx.exe"),
            "nginxDir": str(nginx_dir),
        },
    )

    conn = sqlite3.connect(client.app.state.settings.home / "sqlite.db")
    # 正向代理留空 access_log/error_log 时按监听端口生成 3128_proxy_*.log
    conn.execute(
        "insert into forward (id, name, listen, access_log, error_log) values (?,?,?,?,?)",
        ("fw-1", "正向代理 3128", "3128", "", ""),
    )
    # 四层代理 TCP 默认按端口生成 9000_tcp_*.log
    conn.execute(
        "insert into server (id, listen, proxy_type, access_log, error_log) values (?,?,?,?,?)",
        ("srv-tcp", "9000", "1", "", ""),
    )
    # 四层代理 UDP 自定义文件名，同样会加端口前缀
    conn.execute(
        "insert into server (id, listen, proxy_type, access_log, error_log) values (?,?,?,?,?)",
        (
            "srv-udp",
            "9001",
            "2",
            "logs/udp_access.log nginxwebui_stream buffer=32k flush=5s",
            "logs/udp_error.log warn",
        ),
    )
    conn.commit()
    conn.close()

    listing = client.post("/adminPage/log/files").json()["obj"]
    by_name = {item["name"]: item for item in listing["files"]}
    assert by_name["3128_proxy_access.log"]["sources"] == ["正向代理 3128"]
    assert by_name["3128_proxy_error.log"]["sources"] == ["正向代理 3128"]
    assert by_name["9000_tcp_access.log"]["sources"] == ["四层代理 TCP 9000"]
    assert by_name["9001_udp_access.log"]["sources"] == ["四层代理 UDP 9001"]
    assert by_name["9001_udp_error.log"]["sources"] == ["四层代理 UDP 9001"]
    assert by_name["access.log"]["sources"] == []
    assert by_name["access.log"]["rotated"] is False
    assert by_name["3128_proxy_access.log"]["rotated"] is False
    assert by_name["access.log.1"]["rotated"] is True
    assert by_name["access.log.2.gz"]["rotated"] is True


def test_log_history_structure_filters_and_paging(auth_client: TestClient, tmp_path: Path) -> None:
    """历史查询：结构化字段、状态/方法/时间筛选、正则、翻页。"""
    client = auth_client
    nginx_dir = tmp_path / "nginx"
    logs = nginx_dir / "logs"
    logs.mkdir(parents=True)
    (logs / "access.log").write_text(
        '1.1.1.1 - - [26/Oct/2026:10:00:00 +0800] "GET /a HTTP/1.1" 200 12 "-" "UA/1.0"\n'
        '2.2.2.2 - - [26/Oct/2026:10:01:00 +0800] "POST /b HTTP/1.1" 500 0 "-" "UA/2.0" 1.250\n'
        '3.3.3.3 - - [26/Oct/2026:10:02:00 +0800] "GET /c HTTP/1.1" 404 5 "-" "UA/3.0"\n',
        encoding="utf-8",
    )
    (logs / "error.log").write_text(
        "2026/10/26 10:02:00 [error] upstream timeout\n"
        "2026/10/26 10:03:00 [warn] something\n",
        encoding="utf-8",
    )
    client.post(
        "/adminPage/conf/saveCmd",
        data={
            "nginxPath": str(nginx_dir / "conf" / "nginx.conf"),
            "nginxExe": str(nginx_dir / "nginx.exe"),
            "nginxDir": str(nginx_dir),
        },
    )

    def history(**extra):
        payload = {"path": "access.log", "keyword": "", "limit": 200}
        payload.update(extra)
        body = client.post("/adminPage/log/history", data=payload).json()
        return body

    first = history(limit=2)["obj"]
    assert first["count"] == 2
    assert first["matchedCount"] == 3
    assert first["hasMore"] is True
    assert [record["line"] for record in first["records"]] == [2, 3]
    f_full = first["records"][0]["fields"]
    assert f_full["status"] == 500
    assert f_full["method"] == "POST"
    assert f_full["path"] == "/b"
    assert f_full["requestTime"] == 1.25
    assert f_full["remoteAddr"] == "2.2.2.2"
    assert f_full["timeMs"] > 0
    assert first["records"][1]["fields"]["status"] == 404

    earlier = history(limit=2, offset=2)["obj"]
    assert earlier["count"] == 1
    assert earlier["hasMore"] is False
    assert [record["line"] for record in earlier["records"]] == [1]

    only_error = history(status="error")["obj"]
    assert [record["fields"]["status"] for record in only_error["records"]] == [500, 404]

    only_2xx = history(status="2xx")["obj"]
    assert [record["fields"]["status"] for record in only_2xx["records"]] == [200]

    only_post = history(method="POST")["obj"]
    assert only_post["count"] == 1
    assert only_post["records"][0]["fields"]["path"] == "/b"

    using_regex = history(keyword="GET /[ac]", useRegex=1)["obj"]
    assert [record["line"] for record in using_regex["records"]] == [1, 3]

    invalid_regex = history(keyword="[", useRegex=1)
    assert invalid_regex["success"] is False

    # 按时间范围筛选：10:01 之后的两条（10:01:00 与 10:02:00）
    since_ms = first["records"][0]["fields"]["timeMs"]
    in_range = history(since=since_ms)["obj"]
    assert [record["line"] for record in in_range["records"]] == [2, 3]

    errors = history(path="error.log", status="error")["obj"]
    assert errors["count"] == 1
    assert errors["records"][0]["fields"]["level"] == "error"
    assert errors["records"][0]["fields"]["timeMs"] > 0


def test_log_custom_directory(auth_client: TestClient, tmp_path: Path) -> None:
    """日志目录可自定义：默认自动解析，改目录后列表/历史随之切换，清空则恢复自动。"""
    client = auth_client
    nginx_dir = tmp_path / "nginx"
    logs = nginx_dir / "logs"
    logs.mkdir(parents=True)
    (logs / "access.log").write_text("default\n", encoding="utf-8")
    client.post(
        "/adminPage/conf/saveCmd",
        data={
            "nginxPath": str(nginx_dir / "conf" / "nginx.conf"),
            "nginxExe": str(nginx_dir / "nginx.exe"),
            "nginxDir": str(nginx_dir),
        },
    )
    auto = client.post("/adminPage/log/files").json()["obj"]
    assert Path(auto["dir"]) == logs
    assert Path(auto["autoDir"]) == logs
    assert auto["custom"] is False

    custom = tmp_path / "custom-logs"
    custom.mkdir()
    (custom / "my_access.log").write_text(
        '1.1.1.1 - - [26/Oct/2026:10:00:00 +0800] "GET /a HTTP/1.1" 200 1\n', encoding="utf-8"
    )
    changed = client.post("/adminPage/log/setDir", data={"dir": str(custom)}).json()
    assert changed["success"] is True
    listing = changed["obj"]
    assert Path(listing["dir"]) == custom
    assert listing["custom"] is True
    assert [item["name"] for item in listing["files"]] == ["my_access.log"]

    hist = client.post("/adminPage/log/history", data={"path": "my_access.log"}).json()["obj"]
    assert hist["count"] == 1
    assert hist["records"][0]["fields"]["status"] == 200

    missing = client.post("/adminPage/log/setDir", data={"dir": str(tmp_path / "missing")}).json()
    assert missing["success"] is False
    still_custom = client.post("/adminPage/log/files").json()["obj"]
    assert still_custom["custom"] is True
    assert Path(still_custom["dir"]) == custom

    reset = client.post("/adminPage/log/setDir", data={"dir": ""}).json()
    assert reset["success"] is True
    assert reset["obj"]["custom"] is False
    assert Path(reset["obj"]["dir"]) == logs
    assert [item["name"] for item in reset["obj"]["files"]] == ["access.log"]


def test_log_history_date_filter_spans_rotation(auth_client: TestClient, tmp_path: Path) -> None:
    """日志轮转后按日期筛选应跨归档查询：旧日期的行在 .1 / .2.gz 里也能命中。"""
    import gzip
    import os
    from datetime import datetime, timezone, timedelta

    client = auth_client
    nginx_dir = tmp_path / "nginx"
    logs = nginx_dir / "logs"
    logs.mkdir(parents=True)
    tz = timezone(timedelta(hours=8))

    def line(day: str, path: str) -> str:
        return f'1.1.1.1 - - [{day} +0800] "GET {path} HTTP/1.1" 200 1\n'

    def ms(text: str) -> int:
        return int(datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=tz).timestamp() * 1000)

    (logs / "access.log").write_text(line("01/Dec/2026:10:00:00", "/current"), encoding="utf-8")
    (logs / "access.log.1").write_text(line("01/Nov/2026:10:00:00", "/mid"), encoding="utf-8")
    with gzip.open(logs / "access.log.2.gz", "wb") as handle:
        handle.write(line("01/Oct/2026:10:00:00", "/old").encode("utf-8"))
    # 归档的修改时间≈轮转时间，用于从旧到新排序与按 since 剪枝
    os.utime(logs / "access.log.2.gz", (ms("2026-10-02 00:00:00") / 1000, ms("2026-10-02 00:00:00") / 1000))
    os.utime(logs / "access.log.1", (ms("2026-11-02 00:00:00") / 1000, ms("2026-11-02 00:00:00") / 1000))
    client.post(
        "/adminPage/conf/saveCmd",
        data={
            "nginxPath": str(nginx_dir / "conf" / "nginx.conf"),
            "nginxExe": str(nginx_dir / "nginx.exe"),
            "nginxDir": str(nginx_dir),
        },
    )

    # 不带日期：只查当前文件
    plain = client.post("/adminPage/log/history", data={"path": "access.log"}).json()["obj"]
    assert plain["sources"] == ["access.log"]
    assert plain["matchedCount"] == 1

    # 带较早的 since：跨归档，从旧到新
    span = client.post(
        "/adminPage/log/history",
        data={"path": "access.log", "since": ms("2026-10-01 00:00:00"), "until": ms("2026-12-31 00:00:00")},
    ).json()["obj"]
    assert span["sources"] == ["access.log.2.gz", "access.log.1", "access.log"]
    assert span["matchedCount"] == 3
    assert [r["file"] for r in span["records"]] == ["access.log.2.gz", "access.log.1", "access.log"]
    assert "/old" in span["records"][0]["text"]

    # since 晚于所有归档的轮转时间：归档被剪枝，只查当前文件
    recent = client.post(
        "/adminPage/log/history",
        data={"path": "access.log", "since": ms("2026-12-01 00:00:00")},
    ).json()["obj"]
    assert recent["sources"] == ["access.log"]
    assert recent["matchedCount"] == 1

    # 显式选中归档文件：只查该归档
    archive = client.post(
        "/adminPage/log/history",
        data={"path": "access.log.1", "since": ms("2026-10-01 00:00:00")},
    ).json()["obj"]
    assert archive["sources"] == ["access.log.1"]
    assert archive["matchedCount"] == 1
