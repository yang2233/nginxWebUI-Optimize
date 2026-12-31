"""静态站点目标目录白名单：只允许服务数据目录/www 与 nginx html 目录。"""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import dbops
from app import tables as T
from app.config import Settings
from app.db import Database
from app.services import www as www_service

from .conftest import insert_rows


def test_bases_default_data_only(settings: Settings, database: Database) -> None:
    with database.connect() as conn:
        bases = www_service.allowed_bases(settings, conn)
    assert [base["key"] for base in bases] == ["data"]
    assert bases[0]["dir"] == str(settings.www_dir)


def test_bases_include_nginx_html(settings: Settings, database: Database) -> None:
    with database.connect() as conn:
        insert_rows(
            conn,
            T.setting,
            [{"id": "set-nginx-dir", "key": "nginxDir", "value": "/usr/local/nginx"}],
        )
        bases = www_service.allowed_bases(settings, conn)
    nginx = next(base for base in bases if base["key"] == "nginx")
    assert nginx["dir"] == str(Path("/usr/local/nginx/html"))


def test_add_over_within_base_ok(settings: Settings, database: Database) -> None:
    target = settings.www_dir / "site"
    with database.connect() as conn:
        id_ = www_service.add_over(conn, {"dir": str(target), "descr": "ok"}, settings)
        row = www_service.detail(conn, id_)
    assert row is not None
    assert row["dir"] == str(target)


def test_add_over_outside_base_rejected(settings: Settings, database: Database, tmp_path: Path) -> None:
    with database.connect() as conn:
        with pytest.raises(www_service.WwwError, match="必须位于"):
            www_service.add_over(conn, {"dir": str(tmp_path / "elsewhere")}, settings)


def test_add_over_traversal_rejected(settings: Settings, database: Database) -> None:
    escape = settings.www_dir / ".." / "evil"
    with database.connect() as conn:
        with pytest.raises(www_service.WwwError, match="必须位于"):
            www_service.add_over(conn, {"dir": str(escape)}, settings)


def test_site_dir_immutable_after_creation(settings: Settings, database: Database) -> None:
    site = settings.www_dir / "immutable-site"
    with database.connect() as conn:
        id_ = www_service.add_over(conn, {"dir": str(site), "descr": "s"}, settings)
        # 修改目标目录：拒绝
        with pytest.raises(www_service.WwwError, match="不能修改目标目录"):
            www_service.add_over(
                conn, {"id": id_, "dir": str(settings.www_dir / "other-site")}, settings
            )
        # 同一目录（换种写法）可继续更新其它字段
        www_service.add_over(conn, {"id": id_, "dir": str(site).replace("\\", "/"), "descr": "s2"}, settings)
        row = www_service.detail(conn, id_)
    assert row is not None
    assert row["dir"] == str(site)
    assert row["descr"] == "s2"


@pytest.mark.parametrize(
    "name", ["bad name", "子目录", "-abc", "a" * 65, "a/b", "con", "x."]
)
def test_subdir_format_rejected(
    settings: Settings, database: Database, name: str
) -> None:
    target = settings.www_dir / name
    with database.connect() as conn:
        with pytest.raises(www_service.WwwError):
            www_service.add_over(conn, {"dir": str(target)}, settings)


def test_package_status_lifecycle(settings: Settings, database: Database, tmp_path: Path) -> None:
    site = settings.www_dir / "status-site"
    archive = tmp_path / "pkg.zip"
    with zipfile.ZipFile(archive, "w") as zip_file:
        zip_file.writestr("index.html", "hi")
    with database.connect() as conn:
        id_ = www_service.add_over(conn, {"dir": str(site), "descr": "s"}, settings)
        assert www_service.list_all(conn)[0]["packageStatus"] == "none"
        www_service.add_over(
            conn, {"id": id_, "dir": str(site), "dirTemp": str(archive)}, settings
        )
        assert www_service.list_all(conn)[0]["packageStatus"] == "uploaded"
        (site / "index.html").unlink()
        assert www_service.list_all(conn)[0]["packageStatus"] == "empty"


def test_upload_replaces_old_files_with_auto_backup(
    settings: Settings, database: Database, tmp_path: Path
) -> None:
    site = settings.www_dir / "replace-site"
    zip1 = tmp_path / "v1.zip"
    with zipfile.ZipFile(zip1, "w") as zip_file:
        zip_file.writestr("index.html", "v1")
        zip_file.writestr("old.js", "old")
    zip2 = tmp_path / "v2.zip"
    with zipfile.ZipFile(zip2, "w") as zip_file:
        zip_file.writestr("index.html", "v2")
    with database.connect() as conn:
        id_ = www_service.add_over(
            conn, {"dir": str(site), "dirTemp": str(zip1), "descr": "s"}, settings
        )
        assert (site / "old.js").exists()
        # 再次上传：旧文件被清掉，且自动生成一份快照
        www_service.add_over(
            conn, {"id": id_, "dir": str(site), "dirTemp": str(zip2)}, settings
        )
        assert (site / "index.html").read_text(encoding="utf-8") == "v2"
        assert not (site / "old.js").exists()
        backups = www_service.list_backups(settings, conn, id_)
        assert len(backups) == 1
        # 自动快照可恢复第一版
        www_service.restore_backup(settings, conn, id_, backups[0]["name"])
        assert (site / "old.js").exists()
        assert (site / "index.html").read_text(encoding="utf-8") == "v1"


def test_legacy_delete_still_works(settings: Settings, database: Database, tmp_path: Path) -> None:
    legacy_dir = tmp_path / "legacy-delete"
    legacy_dir.mkdir()
    (legacy_dir / www_service.MANAGED_MARKER).write_text("managed", encoding="utf-8")
    (legacy_dir / "index.html").write_text("x", encoding="utf-8")
    with database.connect() as conn:
        id_ = dbops.insert_row(conn, T.www, {"dir": str(legacy_dir), "descr": "老站点"})
        www_service.delete(conn, id_)
        assert www_service.detail(conn, id_) is None
    assert not legacy_dir.exists()


def test_delete_removes_managed_site_files(settings: Settings, database: Database, tmp_path: Path) -> None:
    site = settings.www_dir / "delete-site"
    archive = tmp_path / "del.zip"
    with zipfile.ZipFile(archive, "w") as zip_file:
        zip_file.writestr("index.html", "x")
    with database.connect() as conn:
        id_ = www_service.add_over(
            conn, {"dir": str(site), "dirTemp": str(archive), "descr": "d"}, settings
        )
        assert site.is_dir()
        www_service.delete(conn, id_, settings)
        assert www_service.detail(conn, id_) is None
    assert not site.exists()


def test_delete_skips_unmanaged_directory(
    settings: Settings, database: Database, tmp_path: Path
) -> None:
    other = tmp_path / "not-managed"
    other.mkdir()
    (other / "keep.txt").write_text("keep", encoding="utf-8")
    with database.connect() as conn:
        id_ = dbops.insert_row(conn, T.www, {"dir": str(other)})
        www_service.delete(conn, id_, settings)
        assert www_service.detail(conn, id_) is None
    assert (other / "keep.txt").exists()


def test_api_bases_and_enforcement(auth_client: TestClient) -> None:
    client = auth_client
    bases = client.post("/api/www/getBases").json()
    assert bases["success"] is True
    data_base = next(base for base in bases["obj"] if base["key"] == "data")

    ok_result = client.post(
        "/api/www/addOver",
        data={"dir": data_base["dir"] + "/apisite", "descr": "api"},
    ).json()
    assert ok_result["success"] is True

    bad_result = client.post(
        "/api/www/addOver",
        data={"dir": "/tmp/definitely-outside", "descr": "api"},
    ).json()
    assert bad_result["success"] is False
    assert "必须位于" in bad_result["msg"]


def test_extract_os_error_becomes_www_error(
    settings: Settings, database: Database, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = tmp_path / "site.zip"
    with zipfile.ZipFile(archive, "w") as zip_file:
        zip_file.writestr("index.html", "x")

    def denied(zip_path: Path, target: Path) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(www_service, "_extract_safely", denied)
    with database.connect() as conn:
        with pytest.raises(www_service.WwwError, match="解压失败"):
            www_service.add_over(
                conn,
                {"dir": str(settings.www_dir / "site"), "dirTemp": str(archive)},
                settings,
            )


def _make_site(directory: Path, files: dict[str, str]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    (directory / www_service.MANAGED_MARKER).write_text("managed", encoding="utf-8")


def test_base_root_rejected(settings: Settings, database: Database) -> None:
    with database.connect() as conn:
        with pytest.raises(www_service.WwwError, match="子目录名"):
            www_service.add_over(conn, {"dir": str(settings.www_dir)}, settings)


def test_duplicate_dir_with_mixed_separator_rejected(settings: Settings, database: Database) -> None:
    site = settings.www_dir / "dup-site"
    mixed = str(site).replace("\\", "/")
    with database.connect() as conn:
        www_service.add_over(conn, {"dir": str(site), "descr": "first"}, settings)
        with pytest.raises(www_service.WwwError, match="路径重复"):
            www_service.add_over(conn, {"dir": mixed, "descr": "second"}, settings)
        rows = www_service.list_all(conn)
    assert len(rows) == 1
    assert rows[0]["descr"] == "first"


def test_normalize_dirs_merges_legacy_duplicates(settings: Settings, database: Database) -> None:
    site = settings.www_dir / "legacy-dup"
    mixed = str(site).replace("\\", "/")
    with database.connect() as conn:
        first = dbops.insert_row(
            conn,
            T.www,
            {"dir": mixed, "descr": "老记录", "create_time": "100", "update_time": "100"},
        )
        second = dbops.insert_row(
            conn,
            T.www,
            {"dir": str(site), "descr": "新记录", "create_time": "200", "update_time": "200"},
        )
        removed = www_service.normalize_dirs(conn)
        rows = www_service.list_all(conn)
    assert removed == 1
    assert len(rows) == 1
    assert rows[0]["id"] == second
    assert rows[0]["dir"] == str(site)
    assert first not in {row["id"] for row in rows}


def test_normalize_dirs_canonicalizes_single_record(settings: Settings, database: Database) -> None:
    site = settings.www_dir / "single-site"
    mixed = str(site).replace("\\", "/")
    with database.connect() as conn:
        id_ = dbops.insert_row(
            conn, T.www, {"dir": mixed, "descr": "x", "create_time": "1", "update_time": "1"}
        )
        removed = www_service.normalize_dirs(conn)
        row = www_service.detail(conn, id_)
    assert removed == 0
    assert row is not None
    assert row["dir"] == str(site)
    assert isinstance(row["updateTime"], int)


def test_update_time_present(settings: Settings, database: Database) -> None:
    with database.connect() as conn:
        id_ = www_service.add_over(conn, {"dir": str(settings.www_dir / "site")}, settings)
        row = www_service.detail(conn, id_)
    assert row is not None
    assert isinstance(row["updateTime"], int)
    assert row["updateTime"] > 0


def test_backup_restore_roundtrip(settings: Settings, database: Database) -> None:
    site = settings.www_dir / "bak-site"
    _make_site(site, {"index.html": "v1", "assets/app.js": "js1"})
    with database.connect() as conn:
        id_ = dbops.insert_row(conn, T.www, {"dir": str(site), "descr": ""})
        info = www_service.create_backup(settings, conn, id_)
        assert info["name"].endswith(".zip")
        assert info["size"] > 0
        assert [item["name"] for item in www_service.list_backups(settings, conn, id_)] == [info["name"]]

        (site / "index.html").write_text("v2", encoding="utf-8")
        (site / "extra.txt").write_text("x", encoding="utf-8")
        www_service.restore_backup(settings, conn, id_, info["name"])
        assert (site / "index.html").read_text(encoding="utf-8") == "v1"
        assert (site / "assets/app.js").read_text(encoding="utf-8") == "js1"
        assert not (site / "extra.txt").exists()
        assert (site / www_service.MANAGED_MARKER).is_file()

        www_service.delete_backup(settings, conn, id_, info["name"])
        assert www_service.list_backups(settings, conn, id_) == []

        www_service.create_backup(settings, conn, id_)
        www_service.delete(conn, id_, settings)
        assert not (settings.home / www_service.BACKUP_DIR_NAME / id_).exists()


def test_backup_name_traversal_rejected(settings: Settings, database: Database) -> None:
    site = settings.www_dir / "bak-site2"
    _make_site(site, {"a.txt": "a"})
    with database.connect() as conn:
        id_ = dbops.insert_row(conn, T.www, {"dir": str(site)})
        with pytest.raises(www_service.WwwError):
            www_service.restore_backup(settings, conn, id_, "../evil.zip")
        with pytest.raises(www_service.WwwError):
            www_service.delete_backup(settings, conn, id_, "x.txt")


def test_backup_cap_prunes_oldest(settings: Settings, database: Database) -> None:
    site = settings.www_dir / "cap-site"
    _make_site(site, {"a.txt": "a"})
    with database.connect() as conn:
        id_ = dbops.insert_row(conn, T.www, {"dir": str(site)})
        names = [www_service.create_backup(settings, conn, id_)["name"] for _ in range(12)]
        listed = www_service.list_backups(settings, conn, id_)
    assert len(listed) == www_service.MAX_BACKUPS
    kept = {item["name"] for item in listed}
    assert names[0] not in kept
    assert names[1] not in kept
    assert listed[0]["name"] == names[-1]


def test_restore_unmanaged_rejected(settings: Settings, database: Database, tmp_path: Path) -> None:
    site = tmp_path / "unmanaged"
    site.mkdir()
    (site / "keep.txt").write_text("keep", encoding="utf-8")
    with database.connect() as conn:
        id_ = dbops.insert_row(conn, T.www, {"dir": str(site)})
        info = www_service.create_backup(settings, conn, id_)
        with pytest.raises(www_service.WwwError, match="管理目录"):
            www_service.restore_backup(settings, conn, id_, info["name"])
    assert (site / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_api_backup_restore_flow(auth_client: TestClient, tmp_path: Path) -> None:
    client = auth_client
    bases = client.post("/api/www/getBases").json()["obj"]
    data_base = next(base for base in bases if base["key"] == "data")
    site = Path(data_base["dir"]) / "apibak"
    archive = tmp_path / "s.zip"
    with zipfile.ZipFile(archive, "w") as zip_file:
        zip_file.writestr("index.html", "v1")
    assert client.post(
        "/api/www/addOver", data={"dir": str(site), "dirTemp": str(archive)}
    ).json()["success"]
    row = client.post("/api/www/getList").json()["obj"][0]

    created = client.post("/api/www/backup", data={"id": row["id"]}).json()
    assert created["success"] is True
    name = created["obj"]["name"]
    listed = client.post("/api/www/getBackups", data={"id": row["id"]}).json()["obj"]
    assert listed[0]["name"] == name

    (site / "index.html").write_text("v2", encoding="utf-8")
    assert client.post("/api/www/restore", data={"id": row["id"], "name": name}).json()["success"]
    assert (site / "index.html").read_text(encoding="utf-8") == "v1"

    download = client.post("/api/www/backupDownload", data={"id": row["id"], "name": name})
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("application/zip")
    assert client.post("/api/www/backupDel", data={"id": row["id"], "name": name}).json()["success"]
