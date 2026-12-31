from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.services.conf import write_conf_files


def test_write_conf_files_replaces_managed_set(tmp_path: Path) -> None:
    settings = Settings(home=tmp_path / "home")
    settings.ensure_dirs()
    nginx_path = tmp_path / "nginx.conf"

    write_conf_files(
        settings,
        str(nginx_path),
        "worker_processes auto;\n",
        ["server { listen 80; }\n", "server { listen 443; }\n"],
        ["a.conf", "b.conf"],
    )
    conf_d = tmp_path / "conf.d"
    assert nginx_path.read_text(encoding="utf-8") == "worker_processes auto;\n"
    assert (conf_d / "a.conf").is_file()
    assert (conf_d / "b.conf").is_file()

    write_conf_files(
        settings,
        str(nginx_path),
        "worker_processes 2;\n",
        ["server { listen 8080; }\n"],
        ["a.conf"],
    )
    assert nginx_path.read_text(encoding="utf-8") == "worker_processes 2;\n"
    assert (conf_d / "a.conf").read_text(encoding="utf-8") == "server { listen 8080; }\n"
    assert not (conf_d / "b.conf").exists()
