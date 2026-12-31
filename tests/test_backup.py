"""备份恢复：线上文件备份与整库配置备份。"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import update

from app import dbops
from app import tables as T


def _setup_paths(client: TestClient, home: Path) -> None:
    fake_exe = home / "nginx.exe"
    fake_exe.write_text("", encoding="utf-8")
    response = client.post(
        "/adminPage/conf/saveCmd",
        data={
            "nginxPath": str(home / "nginx.conf"),
            "nginxExe": str(fake_exe),
            "nginxDir": str(home),
        },
    ).json()
    assert response["success"] is True


def test_nginx_backup_is_created_before_next_deploy(auth_client: TestClient, tmp_path: Path) -> None:  # noqa: ANN001
    client = auth_client
    home = tmp_path / "home"
    _setup_paths(client, home)

    # 每次上线前都会备份当前线上文件
    assert client.post("/adminPage/conf/replace", data={"json": "", "descr": "第一次"}).json()["success"]
    page = client.post("/adminPage/backup/nginx/getPage", data={"curr": 1, "limit": 10}).json()["obj"]
    assert page["count"] == 1
    assert page["records"][0]["descr"] == "第一次"

    assert client.post("/adminPage/conf/replace", data={"json": "", "descr": "第二次"}).json()["success"]
    page = client.post("/adminPage/backup/nginx/getPage", data={"curr": 1, "limit": 10}).json()["obj"]
    assert page["count"] == 2
    record = page["records"][0]
    assert record["descr"] == "第二次"
    assert record["fileCount"] >= 1
    assert "content" not in record


def test_nginx_backup_download_is_zip(auth_client: TestClient, tmp_path: Path) -> None:  # noqa: ANN001
    client = auth_client
    home = tmp_path / "home"
    _setup_paths(client, home)

    assert client.post("/adminPage/conf/replace", data={"json": "", "descr": "下载测试"}).json()["success"]
    page = client.post("/adminPage/backup/nginx/getPage", data={"curr": 1, "limit": 10}).json()["obj"]
    backup_id = page["records"][0]["id"]
    response = client.post("/adminPage/backup/nginx/download", data={"id": backup_id})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/zip")
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        names = set(archive.namelist())
        assert "nginx.conf" in names
        assert all(name.startswith("conf.d/") or name == "nginx.conf" for name in names)


def test_nginx_backup_restore_only_touches_files(auth_client: TestClient, tmp_path: Path) -> None:  # noqa: ANN001
    client = auth_client
    home = tmp_path / "home"
    _setup_paths(client, home)

    assert client.post("/adminPage/conf/replace", data={"json": "", "descr": "first"}).json()["success"]
    original = (home / "nginx.conf").read_text(encoding="utf-8")
    created = client.post("/adminPage/backup/nginx/create", data={"descr": "保留点"}).json()
    assert created["success"] is True
    backup_id = created["obj"]["id"]

    (home / "nginx.conf").write_text("# changed\n", encoding="utf-8")
    restored = client.post("/adminPage/backup/nginx/replace", data={"id": backup_id}).json()
    assert restored["success"] is True
    assert (home / "nginx.conf").read_text(encoding="utf-8") == original
    assert "safetyId" not in restored["obj"]

    # 删除备份接口可用
    assert client.post("/adminPage/backup/nginx/del", data={"id": backup_id}).json()["success"]

    # 数据库没有被这个操作改动
    page = client.post("/api/server/getPage", data={"current": 1, "limit": 10}).json()["obj"]
    assert page["count"] == 0


def test_db_backup_roundtrip(auth_client: TestClient) -> None:  # noqa: ANN001
    client = auth_client
    db = client.app.state.db
    with db.connect() as conn:
        dbops.insert_row(conn, T.template, {"name": "备份前模板", "def": "server"})

    created = client.post("/adminPage/backup/db/create", data={"descr": "升级前"}).json()
    assert created["success"] is True
    backup_id = created["obj"]["id"]
    page = client.post("/adminPage/backup/db/getPage", data={"curr": 1, "limit": 10}).json()["obj"]
    assert page["count"] == 1
    assert page["records"][0]["descr"] == "升级前"
    assert page["records"][0]["rowCount"] > 0

    with db.connect() as conn:
        conn.execute(update(T.template).values(name="备份后模板"))

    restored = client.post("/adminPage/backup/db/replace", data={"id": backup_id}).json()
    assert restored["success"] is True
    assert "safetyId" not in restored["obj"]

    with db.connect() as conn:
        names = [row["name"] for row in conn.execute(T.template.select()).mappings()]
    assert names == ["备份前模板"]

    page = client.post("/adminPage/backup/db/getPage", data={"curr": 1, "limit": 10}).json()["obj"]
    assert page["count"] == 1
    assert all(item["descr"] != "恢复前备份" for item in page["records"])


def test_db_backup_download_and_import(auth_client: TestClient) -> None:  # noqa: ANN001
    client = auth_client
    created = client.post("/adminPage/backup/db/create", data={"descr": "导出源"}).json()
    backup_id = created["obj"]["id"]
    downloaded = client.post("/adminPage/backup/db/download", data={"id": backup_id})
    assert downloaded.status_code == 200
    payload = json.loads(downloaded.text)
    assert payload["version"] == 1
    assert "template" in payload

    imported = client.post(
        "/adminPage/backup/db/import",
        files={"file": ("backup.json", downloaded.content, "application/json")},
        data={"descr": "外部导入"},
    ).json()
    assert imported["success"] is True
