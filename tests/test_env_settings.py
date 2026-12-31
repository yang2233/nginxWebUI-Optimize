"""环境变量初始化 nginx 路径设置（Docker 首次启动用）。"""

from __future__ import annotations

from sqlalchemy import insert

from app import tables as T
from app.bootstrap import apply_env_settings
from app.nginx.builder import ConfBuilder
from app.repo import Repo
from app.services import settings as settings_service


def test_nginx_path_env_fills_empty_only(database, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setenv("NGINXWEBUI_NGINX_DIR", "/etc/nginx")
    monkeypatch.setenv("NGINXWEBUI_NGINX_EXE", "/usr/sbin/nginx")
    monkeypatch.setenv("NGINXWEBUI_NGINX_PATH", "/etc/nginx/nginx.conf")

    with database.connect() as conn:
        apply_env_settings(conn)

    with database.connect() as conn:
        assert settings_service.get(conn, "nginxDir") == "/etc/nginx"
        assert settings_service.get(conn, "nginxExe") == "/usr/sbin/nginx"
        assert settings_service.get(conn, "nginxPath") == "/etc/nginx/nginx.conf"
        # 已有配置不被环境变量覆盖
        settings_service.set_value(conn, "nginxDir", "/opt/nginx")

    with database.connect() as conn:
        apply_env_settings(conn)
        assert settings_service.get(conn, "nginxDir") == "/opt/nginx"
        assert settings_service.get(conn, "nginxExe") == "/usr/sbin/nginx"


def test_nginx_path_derived_from_dir_env(database, tmp_path, monkeypatch) -> None:  # noqa: ANN001
    host = tmp_path / "host-nginx"
    (host / "conf").mkdir(parents=True)
    conf = host / "conf" / "nginx.conf"
    conf.write_text("events {}\n", encoding="utf-8")
    monkeypatch.setenv("NGINXWEBUI_NGINX_DIR", str(host))
    monkeypatch.delenv("NGINXWEBUI_NGINX_PATH", raising=False)
    monkeypatch.delenv("NGINXWEBUI_NGINX_EXE", raising=False)

    with database.connect() as conn:
        apply_env_settings(conn)

    with database.connect() as conn:
        assert settings_service.get(conn, "nginxDir") == str(host)
        assert settings_service.get(conn, "nginxPath") == str(conf)
        assert settings_service.get(conn, "nginxExe") in (None, "")


def test_modules_include_env_added_first_and_once(defaults, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setenv("NGINXWEBUI_NGINX_MODULES_INCLUDE", "/etc/nginx/modules-enabled/*.conf")

    with defaults.connect() as conn:
        apply_env_settings(conn)
        rows = Repo(conn).basic_list()
        assert rows[0]["name"] == "include"
        assert rows[0]["value"] == "/etc/nginx/modules-enabled/*.conf"
        assert sum(row["name"] == "include" for row in rows) == 1
        conf = ConfBuilder(Repo(conn)).build_conf(decompose=False).conf
        assert conf.splitlines()[0] == "include /etc/nginx/modules-enabled/*.conf;"

    # 再次启动不重复添加
    with defaults.connect() as conn:
        apply_env_settings(conn)
        assert sum(row["name"] == "include" for row in Repo(conn).basic_list()) == 1


def test_modules_include_env_keeps_existing_include(defaults, monkeypatch) -> None:  # noqa: ANN001
    with defaults.connect() as conn:
        conn.execute(
            insert(T.basic).values(
                id="basic-include",
                name="include",
                value="/etc/nginx/custom-modules.conf",
                seq="0",
            )
        )
    monkeypatch.setenv("NGINXWEBUI_NGINX_MODULES_INCLUDE", "/etc/nginx/modules-enabled/*.conf")

    with defaults.connect() as conn:
        apply_env_settings(conn)
        values = [row["value"] for row in Repo(conn).basic_list() if row["name"] == "include"]
        assert values == ["/etc/nginx/custom-modules.conf"]


def test_nginx_user_env_added_when_missing(defaults, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setenv("NGINXWEBUI_NGINX_USER", "www-data")

    with defaults.connect() as conn:
        apply_env_settings(conn)
        rows = Repo(conn).basic_list()
        assert [row["value"] for row in rows if row["name"] == "user"] == ["www-data"]
        conf = ConfBuilder(Repo(conn)).build_conf(decompose=False).conf
        assert "user www-data;" in conf.splitlines()

    with defaults.connect() as conn:
        apply_env_settings(conn)
        rows = Repo(conn).basic_list()
        assert sum(row["name"] == "user" for row in rows) == 1
