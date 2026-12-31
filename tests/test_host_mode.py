"""高权限容器直连宿主机模式：自动发现、配置读写与宿主 nginx 进程控制。"""

from __future__ import annotations

import base64
import json
import zipfile
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from app import tables as T
from app.config import Settings
from app.main import create_app
from app.services import cert as cert_service
from app.services import exec as exec_service
from app.services import host_env, host_nginx
from app.services import www as www_service


def _twice(value: str) -> str:
    return base64.b64encode(base64.b64encode(value.encode("utf-8"))).decode("ascii")


def _login(client: TestClient) -> None:
    client.get("/adminPage/login/getCode")
    response = client.post(
        "/adminPage/login/login",
        data={"name": _twice("admin"), "pass": _twice("Admin123456"), "code": _twice("1111")},
    ).json()
    assert response["success"] is True


def _save_host_paths(client: TestClient) -> None:
    saved = client.post(
        "/adminPage/conf/saveCmd",
        data={
            "nginxDir": "/etc/nginx",
            "nginxExe": "/usr/sbin/nginx",
            "nginxPath": "/etc/nginx/nginx.conf",
        },
    ).json()
    assert saved["success"] is True, saved


def _write_test_cert(pem_path: Path, key_path: Path, domain: str) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, domain)])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + timedelta(days=365))
        .sign(key, hashes.SHA256())
    )
    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    pem_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def _upload_zip(client: TestClient, tmp_path: Path, filename: str, files: dict[str, str]) -> str:
    archive = tmp_path / filename
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for name, content in files.items():
            zip_file.writestr(name, content)
    uploaded = client.post(
        "/adminPage/main/upload",
        files={"file": (archive.name, archive.read_bytes(), "application/zip")},
    ).json()
    assert uploaded["success"] is True, uploaded
    return uploaded["obj"]


class FakeHost:
    """模拟宿主机 namespace 中的 ps / nginx / kill / systemctl 命令。"""

    def __init__(self, root: Path | None = None) -> None:
        self.running = True
        self.pid = 4321
        self.workers = 2
        self.root = root
        self.reloads: list[int] = []
        self.stops: list[int] = []
        self.starts: list[int] = []
        self.tests: list[list[str]] = []
        self.checked_configs: list[str] = []

    def ps_output(self) -> str:
        if not self.running:
            return ""
        lines = [
            f"{self.pid} 3600 nginx: master process /usr/sbin/nginx -c /etc/nginx/nginx.conf -p /etc/nginx"
        ]
        lines += [f"{self.pid + 1 + index} 3500 nginx: worker process" for index in range(self.workers)]
        return "\n".join(lines)

    def run(self, args: list[str], *, timeout: int = 30) -> tuple[int, str]:
        argv = [str(item) for item in args]
        if argv[0] == "ps":
            return 0, self.ps_output()
        if argv[0] == "/usr/sbin/nginx" and "-V" in argv:
            return 0, (
                "nginx version: nginx/1.24.0\n"
                "configure arguments: --prefix=/etc/nginx --conf-path=/etc/nginx/nginx.conf"
            )
        if argv[0] == "/usr/sbin/nginx" and "-v" in argv:
            return 0, "nginx version: nginx/1.24.0"
        if argv[0] == "/usr/sbin/nginx" and "-t" in argv:
            self.tests.append(argv)
            config = argv[argv.index("-c") + 1]
            if self.root is not None:
                self.checked_configs.append(
                    (self.root / config.lstrip("/")).read_text(encoding="utf-8")
                )
            return 0, (
                f"nginx: the configuration file {config} syntax is ok\n"
                f"nginx: configuration file {config} test is successful"
            )
        if argv[0] == "kill":
            pid = int(argv[-1])
            signal = argv[1]
            if signal == "-HUP":
                self.reloads.append(pid)
            elif signal == "-TERM":
                self.stops.append(pid)
                self.running = False
            return 0, ""
        if argv[0] == "systemctl":
            if argv[1] == "start":
                self.starts.append(self.pid)
                self.running = True
                return 0, "nginx.service started"
            if argv[1] == "stop":
                self.stops.append(self.pid)
                self.running = False
                return 0, "nginx.service stopped"
        return 0, ""


@pytest.fixture()
def host_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):  # noqa: ANN201
    root = tmp_path / "host-root"
    (root / "etc" / "nginx" / "conf.d").mkdir(parents=True)
    (root / "usr" / "sbin").mkdir(parents=True)
    (root / "run" / "systemd" / "system").mkdir(parents=True)
    (root / "usr" / "sbin" / "nginx").write_text("#!/bin/sh\n", encoding="utf-8")
    (root / "etc" / "nginx" / "nginx.conf").write_text(
        "# host nginx marker\nevents {}\nhttp { include conf.d/*.conf; }\n", encoding="utf-8"
    )
    (root / "etc" / "nginx" / "conf.d" / "host-site.conf").write_text(
        "server { listen 8088; server_name host.example.com; }\n", encoding="utf-8"
    )
    fake = FakeHost(root)
    host_nginx._probe_cache.clear()
    host_nginx._version_cache.clear()
    monkeypatch.setenv("NGINXWEBUI_HOST_MODE", "1")
    monkeypatch.setenv("NGINXWEBUI_HOST_ROOT", str(root))
    monkeypatch.delenv("NGINXWEBUI_HOST_EXEC_PREFIX", raising=False)
    monkeypatch.setattr(exec_service, "run", fake.run)
    monkeypatch.setattr(host_nginx, "_host_proc_exe", lambda pid: "")
    monkeypatch.setattr("app.captcha.new_code", lambda length=5: "1111")
    settings = Settings(home=tmp_path / "home")
    app = create_app(settings, init_admin="admin", init_pass="Admin123456")
    client = TestClient(app)
    _login(client)
    return client, root, fake


def test_host_path_helpers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "host-root"
    monkeypatch.setenv("NGINXWEBUI_HOST_MODE", "1")
    monkeypatch.setenv("NGINXWEBUI_HOST_ROOT", str(root))
    assert host_env.local_path("/etc/nginx/nginx.conf") == root / "etc/nginx/nginx.conf"
    assert host_env.host_path(root / "etc/nginx/nginx.conf") == "/etc/nginx/nginx.conf"
    assert host_env.normalize_host_path(str(root / "etc/nginx/nginx.conf")) == "/etc/nginx/nginx.conf"
    assert host_env.enabled() is True


def test_host_mode_health_and_manual_paths(host_mode) -> None:  # noqa: ANN001
    client, root, fake = host_mode
    health = client.get("/adminPage/about/health").json()
    assert health["hostMode"] is True

    # 宿主机直连模式不再自动发现/回填路径，需与普通模式一样手动配置或自动检测
    assert client.post("/adminPage/conf/getKey", data={"key": "nginxExe"}).json()["obj"] in ("", None)
    assert client.post("/adminPage/conf/getKey", data={"key": "nginxPath"}).json()["obj"] in ("", None)
    assert client.post("/adminPage/conf/getKey", data={"key": "nginxDir"}).json()["obj"] in ("", None)

    _save_host_paths(client)
    assert client.post("/adminPage/conf/getKey", data={"key": "nginxExe"}).json()["obj"] == "/usr/sbin/nginx"
    assert client.post("/adminPage/conf/getKey", data={"key": "nginxPath"}).json()["obj"] == "/etc/nginx/nginx.conf"
    assert client.post("/adminPage/conf/getKey", data={"key": "nginxDir"}).json()["obj"] == "/etc/nginx"

    org = client.post("/adminPage/conf/loadOrg", data={"nginxPath": "/etc/nginx/nginx.conf"}).json()
    assert org["success"] is True
    assert "# host nginx marker" in org["obj"]["conf"]
    assert [item["name"] for item in org["obj"]["fileList"]] == ["host-site.conf"]
    assert "host.example.com" in org["obj"]["fileList"][0]["conf"]
    assert (root / "etc/nginx/nginx.conf").is_file()


def test_host_mode_discovers_exe_from_proc_when_ps_path_is_unusable(
    host_mode, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: ANN001
    _client, root, fake = host_mode
    custom_exe = root / "opt" / "custom" / "nginx"
    custom_exe.parent.mkdir(parents=True)
    custom_exe.write_text("#!/bin/sh\n", encoding="utf-8")
    fake.ps_output = lambda: "\n".join(
        [
            f"{fake.pid} 3600 nginx: master process nginx -g daemon off;",
            f"{fake.pid + 1} 3500 nginx: worker process",
        ]
    )
    monkeypatch.setattr(
        host_nginx,
        "_host_proc_exe",
        lambda pid: "/opt/custom/nginx" if pid == fake.pid else "",
    )

    info = host_nginx.discover()
    assert info.running is True
    assert info.exe == "/opt/custom/nginx"
    assert info.config_path == "/etc/nginx/nginx.conf"


def test_host_mode_falls_back_to_host_namespace_executable(
    host_mode, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: ANN001
    _client, root, fake = host_mode
    # 模拟 /host 视角看不到可用可执行文件（绝对符号链接、独立挂载等）
    (root / "usr" / "sbin" / "nginx").unlink()
    fake.ps_output = lambda: "\n".join(
        [
            f"{fake.pid} 3600 nginx: master process /opt/custom/nginx -g daemon off;",
            f"{fake.pid + 1} 3500 nginx: worker process",
        ]
    )
    calls: list[list[str]] = []

    def fake_find(candidates: list[str]) -> str:
        calls.append(list(candidates))
        return "/opt/custom/nginx"

    monkeypatch.setattr(host_nginx, "_host_find_executable", fake_find)

    info = host_nginx.discover()
    assert info.exe == "/opt/custom/nginx"
    assert calls
    assert "/opt/custom/nginx" in calls[-1]
    assert exec_service.resolve_executable("/opt/custom/nginx") == "/opt/custom/nginx"


def test_host_find_executable_checks_host_namespace(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(args: list[str], *, timeout: int = 10) -> tuple[int, str]:
        calls.append([str(item) for item in args])
        return 0, "/opt/custom/nginx\n"

    monkeypatch.setattr(host_nginx, "_run", fake_run)
    found = host_nginx._host_find_executable(["/usr/sbin/nginx", "nginx"])
    assert found == "/opt/custom/nginx"
    argv = calls[0]
    assert argv[:3] == ["/bin/sh", "-c", host_nginx._HOST_FIND_SCRIPT]
    assert argv[3] == "sh"
    assert argv[4:] == ["/usr/sbin/nginx"]
    assert "command -v" in argv[2]


def test_host_processes_uses_legacy_procps_compatible_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CentOS 7 的 procps-ng 3.3.10 不认 `pid=,args=` 逗号写法，需拆成多个 -o。"""
    calls: list[list[str]] = []

    def fake_run(args: list[str], timeout: int = 10) -> tuple[int, str]:
        calls.append([str(item) for item in args])
        if "etimes=" in args:
            return 1, 'error: unknown user-defined format specifier "etimes"'
        return 0, (
            "12898 nginx: master process /opt/vany/app/nginx/sbin/nginx\n"
            "16005 nginx: worker process\n"
        )

    monkeypatch.setattr(host_nginx, "_run", fake_run)
    items = host_nginx._host_processes()
    assert [item["pid"] for item in items] == [12898, 16005]
    assert "master process" in items[0]["args"]
    assert len(calls) == 2
    assert calls[0] == [
        "ps",
        "-e",
        "-o",
        "pid=",
        "-o",
        "etimes=",
        "-o",
        "args=",
    ]
    assert calls[1] == ["ps", "-e", "-o", "pid=", "-o", "args="]
    assert all("pid=," not in part for call in calls for part in call)


def test_host_processes_falls_back_to_local_ps(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_run(args: list[str], timeout: int = 10) -> tuple[int, str]:
        return 1, "nsenter: permission denied"

    def local_run(args: list[str], timeout: int = 10) -> tuple[int, str]:
        if "etimes=" in args:
            return 1, 'error: unknown user-defined format specifier "etimes"'
        return 0, "12898 nginx: master process /opt/vany/app/nginx/sbin/nginx\n"

    monkeypatch.setattr(host_nginx, "_run", failing_run)
    monkeypatch.setattr(host_nginx, "_run_local", local_run)
    items = host_nginx._host_processes()
    assert len(items) == 1
    assert items[0]["pid"] == 12898
    assert "nginx: master process" in items[0]["args"]


def test_host_mode_detects_custom_nginx_install(host_mode) -> None:  # noqa: ANN001
    client, root, fake = host_mode
    install = root / "opt" / "vany" / "app" / "nginx"
    (install / "sbin").mkdir(parents=True)
    (install / "conf").mkdir(parents=True)
    (install / "logs").mkdir()
    (install / "temp").mkdir()
    (install / "sbin" / "nginx").write_text("#!/bin/sh\n", encoding="utf-8")
    (install / "conf" / "nginx.conf").write_text("events {}\n", encoding="utf-8")

    def custom_ps() -> str:
        if not fake.running:
            return ""
        lines = [
            f"{fake.pid} 3600 nginx: master process /opt/vany/app/nginx/sbin/nginx",
            f"{fake.pid + 1} 3500 nginx: worker process",
            f"{fake.pid + 2} 3500 nginx: worker process",
            f"{fake.pid + 3} 3400 nginx: cache manager process",
        ]
        return "\n".join(lines)

    fake.ps_output = custom_ps
    info = host_nginx.discover()
    assert info.running is True
    assert info.master_pid == fake.pid
    assert info.workers == 2
    assert info.uptime_seconds == 3600
    assert info.exe == "/opt/vany/app/nginx/sbin/nginx"
    assert info.config_path == "/opt/vany/app/nginx/conf/nginx.conf"
    assert info.prefix == "/opt/vany/app/nginx"
    assert "运行中" in client.post("/adminPage/conf/nginxStatus").json()["obj"]


def test_host_mode_start_uses_saved_custom_paths(
    host_mode, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: ANN001
    client, root, fake = host_mode
    install = root / "opt" / "vany" / "app" / "nginx"
    (install / "sbin").mkdir(parents=True)
    (install / "conf").mkdir(parents=True)
    (install / "logs").mkdir()
    (install / "temp").mkdir()
    (install / "sbin" / "nginx").write_text("#!/bin/sh\n", encoding="utf-8")
    (install / "conf" / "nginx.conf").write_text("events {}\n", encoding="utf-8")

    saved = client.post(
        "/adminPage/conf/saveCmd",
        data={
            "nginxDir": "/opt/vany/app/nginx",
            "nginxExe": "/opt/vany/app/nginx/sbin/nginx",
            "nginxPath": "/opt/vany/app/nginx/conf/nginx.conf",
        },
    ).json()
    assert saved["success"] is True, saved

    fake.running = False

    def custom_ps() -> str:
        if not fake.running:
            return ""
        return "\n".join(
            [
                f"{fake.pid} 3600 nginx: master process /opt/vany/app/nginx/sbin/nginx",
                f"{fake.pid + 1} 3500 nginx: worker process",
            ]
        )

    fake.ps_output = custom_ps
    original_is_dir = host_nginx._host_is_dir
    monkeypatch.setattr(
        host_nginx,
        "_host_is_dir",
        lambda path: False if path == "/run/systemd/system" else original_is_dir(path),
    )
    started: list[list[str]] = []

    def fake_start(args: list[str]) -> tuple[int, str]:
        started.append(list(args))
        fake.running = True
        return 0, ""

    monkeypatch.setattr(exec_service, "start_detached", fake_start)
    result = client.post("/adminPage/conf/runCmd", data={"cmd": "startNormal"}).json()
    assert result["success"] is True
    assert "运行成功" in result["obj"], result
    assert "失败" not in result["obj"]
    assert started == [
        [
            "/opt/vany/app/nginx/sbin/nginx",
            "-c",
            "/opt/vany/app/nginx/conf/nginx.conf",
            "-p",
            "/opt/vany/app/nginx",
        ]
    ]
    assert "运行中" in client.post("/adminPage/conf/nginxStatus").json()["obj"]


def test_host_mode_check_uses_host_nginx_and_pending_config(host_mode) -> None:  # noqa: ANN001
    client, root, fake = host_mode
    _save_host_paths(client)
    client.post("/api/basic/insertOrUpdateBasic", data={"name": "worker_processes", "value": "auto"})
    client.post(
        "/api/basic/insertOrUpdateHttp",
        data={"name": "default_type", "value": "application/octet-stream"},
    )

    result = client.post("/adminPage/conf/check").json()
    assert result["success"] is True, result
    assert "校验成功" in result["obj"]
    assert fake.tests, "应当调用宿主机 nginx -t"
    args = fake.tests[-1]
    config_arg = args[args.index("-c") + 1]
    assert config_arg.startswith("/tmp/nginxwebui-check-")
    assert args[args.index("-p") + 1] == "/etc/nginx"
    assert "worker_processes auto;" in fake.checked_configs[-1]
    # 临时校验目录已清理
    assert not list((root / "tmp").glob("nginxwebui-check-*"))


def test_host_mode_save_writes_host_config_and_backs_up(host_mode) -> None:  # noqa: ANN001
    client, root, _fake = host_mode
    _save_host_paths(client)
    client.post("/api/basic/insertOrUpdateBasic", data={"name": "worker_processes", "value": "auto"})
    client.post(
        "/api/basic/insertOrUpdateHttp",
        data={"name": "default_type", "value": "application/octet-stream"},
    )

    saved = client.post("/adminPage/conf/replace", data={"descr": "容器直连保存宿主配置"}).json()
    assert saved["success"] is True, saved
    host_conf = root / "etc/nginx/nginx.conf"
    assert "worker_processes auto;" in host_conf.read_text(encoding="utf-8")
    assert "# host nginx marker" not in host_conf.read_text(encoding="utf-8")

    backups = client.post("/adminPage/backup/nginx/getPage", data={"current": 1, "limit": 10}).json()
    records = backups["obj"]["records"]
    assert records and records[0]["descr"] == "容器直连保存宿主配置"

    org = client.post("/adminPage/conf/loadOrg", data={"nginxPath": "/etc/nginx/nginx.conf"}).json()
    assert org["success"] is True
    assert "worker_processes auto;" in org["obj"]["conf"]


def test_host_mode_process_control(host_mode) -> None:  # noqa: ANN001
    client, root, fake = host_mode
    status = client.post("/adminPage/conf/nginxStatus").json()
    assert "运行中" in status["obj"]

    reloaded = client.post("/adminPage/conf/reload").json()
    assert reloaded["success"] is True, reloaded
    assert fake.reloads == [4321]

    stopped = client.post("/adminPage/conf/runCmd", data={"cmd": "stopNormal", "type": ""}).json()
    assert stopped["success"] is True, stopped
    assert "运行成功" in stopped["obj"]
    assert fake.stops == [4321]
    assert "未运行" in client.post("/adminPage/conf/nginxStatus").json()["obj"]

    started = client.post("/adminPage/conf/runCmd", data={"cmd": "startNormal", "type": ""}).json()
    assert started["success"] is True, started
    assert fake.starts == [4321]
    assert "运行中" in client.post("/adminPage/conf/nginxStatus").json()["obj"]

    summary = client.post("/adminPage/monitor/summary").json()["obj"]
    assert summary["nginx"]["running"] is True
    assert summary["nginx"]["pid"] == 4321
    assert summary["nginx"]["workers"] == 2
    assert all(item.get("title") != "nginx 未运行" for item in summary["alerts"])


def test_host_mode_scan_and_path_settings(host_mode) -> None:  # noqa: ANN001
    client, root, _fake = host_mode

    # 只扫描用户填写的目录；不再通过宿主进程/全局路径自动补全
    partial = client.post("/adminPage/conf/scanDir", data={"nginxDir": "/etc/nginx"}).json()
    assert partial["success"] is True
    assert partial["obj"]["nginxPath"] == "/etc/nginx/nginx.conf"
    assert partial["obj"]["nginxExe"] == ""

    install = root / "usr" / "local" / "nginx"
    (install / "sbin").mkdir(parents=True)
    (install / "conf").mkdir(parents=True)
    (install / "sbin" / "nginx").write_text("#!/bin/sh\n", encoding="utf-8")
    (install / "conf" / "nginx.conf").write_text("events {}\n", encoding="utf-8")

    scanned = client.post("/adminPage/conf/scanDir", data={"nginxDir": "/usr/local/nginx"}).json()
    assert scanned["success"] is True
    assert scanned["obj"]["nginxDir"] == "/usr/local/nginx"
    assert scanned["obj"]["nginxExe"] == "/usr/local/nginx/sbin/nginx"
    assert scanned["obj"]["nginxPath"] == "/usr/local/nginx/conf/nginx.conf"

    saved = client.post(
        "/adminPage/conf/saveCmd",
        data={
            "nginxDir": "/usr/local/nginx",
            "nginxExe": "/usr/local/nginx/sbin/nginx",
            "nginxPath": "/usr/local/nginx/conf/nginx.conf",
        },
    ).json()
    assert saved["success"] is True
    assert saved["obj"]["nginxPath"] == "/usr/local/nginx/conf/nginx.conf"
    assert saved["obj"]["nginxExe"] == "/usr/local/nginx/sbin/nginx"
    assert (root / "etc/nginx/nginx.conf").is_file()


def test_host_start_falls_back_to_direct_nginx(host_mode, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: ANN001
    _client, _root, fake = host_mode
    fake.running = False
    monkeypatch.setattr(host_nginx, "_host_is_dir", lambda path: False if path == "/run/systemd/system" else True)
    started: list[list[str]] = []

    def fake_start(args: list[str]) -> tuple[int, str]:
        started.append(args)
        fake.running = True
        return 0, ""

    monkeypatch.setattr(exec_service, "start_detached", fake_start)
    ok, output = host_nginx.start_nginx()
    assert ok is True, output
    assert started == [["/usr/sbin/nginx", "-c", "/etc/nginx/nginx.conf", "-p", "/etc/nginx"]]


def test_host_data_mount_mapping_from_mountinfo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NGINXWEBUI_HOST_MODE", "1")
    host_root = tmp_path / "host-root"
    monkeypatch.setenv("NGINXWEBUI_HOST_ROOT", str(host_root))
    monkeypatch.delenv("NGINXWEBUI_HOST_DATA_DIR", raising=False)

    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(
        "\n".join(
            [
                "10 1 0:30 / / rw - overlay overlay rw",
                "11 10 0:31 / /host rw - ext4 /dev/sda1 rw",
                "12 10 0:32 /var/lib/nginxwebui/data /app/data rw - ext4 /dev/sda1 rw",
                "13 10 0:33 /srv/certs /app/data/cert rw - ext4 /dev/sdb1 rw",
                "14 10 0:34 /srv/my\\040data /app/custom rw - ext4 /dev/sda1 rw",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(host_env, "MOUNTINFO_PATH", str(mountinfo))
    host_env._detect_host_data_dir.cache_clear()

    settings = Settings(home=Path("/app/data"))
    assert host_env.host_data_dir(settings) == "/var/lib/nginxwebui/data"
    assert host_env.app_host_path("/app/data/cert/site.pem", settings) == (
        "/var/lib/nginxwebui/data/cert/site.pem"
    )
    assert host_env.app_local_path("/var/lib/nginxwebui/data/cert/site.pem", settings) == Path(
        "/app/data/cert/site.pem"
    )
    assert host_env.app_local_path("/app/data/cert/site.pem", settings) == Path(
        "/app/data/cert/site.pem"
    )
    assert host_env.app_host_path("/etc/nginx/nginx.conf", settings) == "/etc/nginx/nginx.conf"
    assert host_env.app_local_path("/etc/nginx/nginx.conf", settings) == (
        host_root / "etc/nginx/nginx.conf"
    )

    # 嵌套挂载优先匹配最长挂载点；mountinfo 的空格转义还原为真实路径
    sample = "\n".join(
        [
            "10 1 0:30 / / rw - overlay overlay rw",
            "11 10 0:31 / /host rw - ext4 /dev/sda1 rw",
            "12 10 0:32 /var/lib/nginxwebui/data /app/data rw - ext4 /dev/sda1 rw",
            "13 10 0:33 /srv/certs /app/data/cert rw - ext4 /dev/sdb1 rw",
            "14 10 0:34 /srv/my\\040data /app/custom rw - ext4 /dev/sda1 rw",
        ]
    )
    assert host_env._host_data_from_mountinfo("/app/data/cert/sub", sample) == "/srv/certs/sub"
    assert host_env._host_data_from_mountinfo("/app/custom", sample) == "/srv/my data"
    assert host_env._host_data_from_mountinfo("/app/unmounted", sample) == ""

    monkeypatch.setenv("NGINXWEBUI_HOST_DATA_DIR", "/mnt/nginx webui/data")
    assert host_env.host_data_dir(settings) == "/mnt/nginx webui/data"


def test_host_mode_uploaded_cert_health_download_and_delete(
    host_mode, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: ANN001
    client, _root, _fake = host_mode
    monkeypatch.setenv("NGINXWEBUI_HOST_DATA_DIR", "/srv/nginxwebui/data")
    settings = client.app.state.settings

    pem = tmp_path / "STAR_vanytech_com.pem"
    key = tmp_path / "STAR_vanytech_com.key"
    _write_test_cert(pem, key, "*.vanytech.com")

    uploaded_pem = client.post(
        "/adminPage/main/upload",
        files={"file": (pem.name, pem.read_bytes(), "application/x-pem-file")},
    ).json()
    uploaded_key = client.post(
        "/adminPage/main/upload",
        files={"file": (key.name, key.read_bytes(), "application/octet-stream")},
    ).json()
    assert uploaded_pem["success"] is True and uploaded_key["success"] is True

    saved = client.post(
        "/api/cert/addOver",
        data={
            "domain": "*.vanytech.com,vanytech.com",
            "type": "1",
            "source": "upload",
            "pem": uploaded_pem["obj"],
            "key": uploaded_key["obj"],
        },
    ).json()
    assert saved["success"] is True, saved
    row = saved["obj"]
    host_root = "/srv/nginxwebui/data"
    assert row["pem"].startswith(host_root + "/cert/")
    assert row["key"].startswith(host_root + "/cert/")
    assert row["pem"].endswith("/STAR_vanytech_com.pem")

    local_pem = cert_service._host_local(row["pem"], settings)
    local_key = cert_service._host_local(row["key"], settings)
    assert local_pem.is_file() and local_key.is_file()

    page = client.post("/api/cert/getPage", data={"current": 1, "limit": 10}).json()
    assert page["success"] is True
    record = next(item for item in page["obj"]["records"] if item["id"] == row["id"])
    assert record["fileState"] == "ok"
    assert record["fileError"] == ""
    assert record["pem"] == row["pem"]
    assert record["source"] == "upload"

    detail = client.post("/adminPage/cert/detail", data={"id": row["id"]}).json()
    assert detail["success"] is True
    assert detail["obj"]["fileState"] == "ok"
    assert detail["obj"]["pem"] == row["pem"]

    download = client.get(f"/adminPage/cert/download?id={row['id']}")
    assert download.status_code == 200
    with zipfile.ZipFile(BytesIO(download.content)) as archive:
        assert sorted(archive.namelist()) == ["STAR_vanytech_com.key", "STAR_vanytech_com.pem"]

    deleted = client.post("/api/cert/del", data={"id": row["id"]}).json()
    assert deleted["success"] is True, deleted
    assert not local_pem.exists()
    assert not local_key.exists()


def test_host_mode_manual_host_cert_drives_proxy_config(
    host_mode, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: ANN001
    client, _root, fake = host_mode
    monkeypatch.setenv("NGINXWEBUI_HOST_DATA_DIR", "/srv/nginxwebui/data")
    settings = client.app.state.settings

    directory = settings.cert_dir / "manual.host.local"
    directory.mkdir(parents=True, exist_ok=True)
    pem = directory / "manual.pem"
    key = directory / "manual.key"
    _write_test_cert(pem, key, "manual.host.local")
    host_pem = "/srv/nginxwebui/data/cert/manual.host.local/manual.pem"
    host_key = "/srv/nginxwebui/data/cert/manual.host.local/manual.key"

    parsed = client.post("/adminPage/cert/parseDomains", data={"path": host_pem}).json()
    assert parsed["success"] is True, parsed
    assert parsed["obj"] == ["manual.host.local"]

    uploaded = client.post(
        "/adminPage/server/uploadCert",
        files={"file": ("server-use.pem", pem.read_bytes(), "application/x-pem-file")},
    ).json()
    assert uploaded["success"] is True, uploaded
    assert uploaded["obj"].startswith("/srv/nginxwebui/data/cert/")
    listed = client.post("/adminPage/server/certFiles").json()
    assert listed["success"] is True
    assert uploaded["obj"] in {item["path"] for item in listed["obj"]}

    # 域名留空时从宿主机路径解析；入库保留宿主机可见路径
    saved = client.post(
        "/api/cert/addOver",
        data={"type": "1", "source": "local", "pem": host_pem, "key": host_key},
    ).json()
    assert saved["success"] is True, saved
    row = saved["obj"]
    assert row["domain"] == "manual.host.local"
    assert row["pem"] == host_pem
    assert row["key"] == host_key

    server_payload = {
        "serverName": "manual.host.local",
        "listen": "8443",
        "ssl": 1,
        "http2": 0,
        "enable": True,
        "descr": "宿主机证书站点",
        "proxyType": 0,
        "pem": host_pem,
        "key": host_key,
    }
    saved_server = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(server_payload, ensure_ascii=False),
            "serverParamJson": "[]",
            "locationJson": json.dumps(
                [{"path": "/", "type": 0, "value": "http://127.0.0.1:9000/"}]
            ),
        },
    ).json()
    assert saved_server["success"] is True, saved_server

    loaded = client.post("/adminPage/conf/loadConf").json()
    assert loaded["success"] is True
    config_text = loaded["obj"]["conf"] + "\n".join(
        item["conf"] for item in loaded["obj"]["fileList"]
    )
    assert f"ssl_certificate {host_pem};" in config_text
    assert str(directory).replace("\\", "/") not in config_text

    _save_host_paths(client)
    checked = client.post("/adminPage/conf/check").json()
    assert checked["success"] is True, checked
    assert host_pem in fake.checked_configs[-1]


def test_host_mode_startup_migrates_legacy_cert_paths(
    host_mode, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: ANN001
    client, _root, _fake = host_mode
    settings = client.app.state.settings
    legacy_dir = settings.cert_dir / "legacy.host.local"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    pem = legacy_dir / "legacy.pem"
    key = legacy_dir / "legacy.key"
    _write_test_cert(pem, key, "legacy.host.local")
    legacy_pem = str(pem).replace("\\", "/")
    legacy_key = str(key).replace("\\", "/")

    with client.app.state.db.connect() as conn:
        conn.execute(
            insert(T.cert).values(
                id="cert-legacy",
                domain="legacy.host.local",
                type="1",
                pem=legacy_pem,
                key=legacy_key,
            )
        )
        conn.execute(
            insert(T.server).values(
                id="srv-legacy",
                server_name="legacy.host.local",
                listen="9443",
                proxy_type="0",
                ssl="1",
                enable="true",
                pem=legacy_pem,
                key=legacy_key,
                seq="9443",
            )
        )

    monkeypatch.setenv("NGINXWEBUI_HOST_DATA_DIR", "/srv/nginxwebui/data")
    second_app = create_app(settings, init_admin="admin", init_pass="Admin123456")
    second_app.state.db.close()

    expected_pem = "/srv/nginxwebui/data/cert/legacy.host.local/legacy.pem"
    expected_key = "/srv/nginxwebui/data/cert/legacy.host.local/legacy.key"
    with client.app.state.db.connect() as conn:
        cert_row = (
            conn.execute(select(T.cert).where(T.cert.c.id == "cert-legacy")).mappings().one()
        )
        server_row = (
            conn.execute(select(T.server).where(T.server.c.id == "srv-legacy")).mappings().one()
        )
    assert cert_row["pem"] == expected_pem
    assert cert_row["key"] == expected_key
    assert server_row["pem"] == expected_pem
    assert server_row["key"] == expected_key

    page = client.post("/api/cert/getPage", data={"current": 1, "limit": 10}).json()
    record = next(item for item in page["obj"]["records"] if item["id"] == "cert-legacy")
    assert record["fileState"] == "ok"
    assert record["source"] == "upload"
    assert record["pem"] == expected_pem

    loaded = client.post("/adminPage/conf/loadConf").json()
    config_text = loaded["obj"]["conf"] + "\n".join(
        item["conf"] for item in loaded["obj"]["fileList"]
    )
    assert f"ssl_certificate {expected_pem};" in config_text
    assert legacy_pem not in config_text


def test_host_mode_static_sites_and_proxy_root_use_host_paths(
    host_mode, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: ANN001
    client, root, _fake = host_mode
    monkeypatch.setenv("NGINXWEBUI_HOST_DATA_DIR", "/srv/nginxwebui/data")
    settings = client.app.state.settings
    _save_host_paths(client)

    bases = client.post("/api/www/getBases").json()
    assert bases["success"] is True, bases
    by_key = {item["key"]: item for item in bases["obj"]}
    assert by_key["data"]["dir"] == "/srv/nginxwebui/data/www"
    assert by_key["nginx"]["dir"] == "/etc/nginx/html"

    data_temp = _upload_zip(
        client,
        tmp_path,
        "data-v1.zip",
        {"index.html": "v1", "assets/app.js": "js1"},
    )
    data_dir = "/srv/nginxwebui/data/www/host-site"
    created = client.post(
        "/api/www/addOver",
        data={"dir": data_dir, "dirTemp": data_temp, "descr": "宿主机静态站点"},
    ).json()
    assert created["success"] is True, created
    data_local = settings.home / "www" / "host-site"
    assert (data_local / "index.html").read_text(encoding="utf-8") == "v1"
    assert (data_local / "assets" / "app.js").read_text(encoding="utf-8") == "js1"

    nginx_temp = _upload_zip(client, tmp_path, "nginx-v1.zip", {"index.html": "nginx"})
    nginx_dir = "/etc/nginx/html/host-nginx-site"
    created_nginx = client.post(
        "/api/www/addOver",
        data={"dir": nginx_dir, "dirTemp": nginx_temp, "descr": "nginx html 站点"},
    ).json()
    assert created_nginx["success"] is True, created_nginx
    nginx_local = root / "etc" / "nginx" / "html" / "host-nginx-site"
    assert (nginx_local / "index.html").read_text(encoding="utf-8") == "nginx"

    rows = client.post("/api/www/getList").json()
    assert rows["success"] is True
    by_dir = {row["dir"]: row for row in rows["obj"]}
    assert by_dir[data_dir]["packageStatus"] == "uploaded"
    assert by_dir[nginx_dir]["packageStatus"] == "uploaded"
    assert str(data_local).replace("\\", "/") not in by_dir

    backup = client.post("/api/www/backup", data={"id": by_dir[data_dir]["id"]}).json()
    assert backup["success"] is True, backup
    backup_name = backup["obj"]["name"]
    data_temp2 = _upload_zip(client, tmp_path, "data-v2.zip", {"index.html": "v2"})
    replaced = client.post(
        "/api/www/addOver",
        data={"id": by_dir[data_dir]["id"], "dir": data_dir, "dirTemp": data_temp2},
    ).json()
    assert replaced["success"] is True, replaced
    assert (data_local / "index.html").read_text(encoding="utf-8") == "v2"
    restored = client.post(
        "/api/www/restore",
        data={"id": by_dir[data_dir]["id"], "name": backup_name},
    ).json()
    assert restored["success"] is True, restored
    assert (data_local / "index.html").read_text(encoding="utf-8") == "v1"

    server_payload = {
        "serverName": "static.host.local",
        "listen": "8088",
        "ssl": 0,
        "enable": True,
        "descr": "静态站点",
        "proxyType": 0,
    }
    locations = [
        {
            "path": "/",
            "type": 1,
            "rootPath": data_dir,
            "rootPage": "index.html",
            "rootType": "root",
        }
    ]
    legacy_container_dir = str(data_local).replace("\\", "/")
    preview = client.post(
        "/adminPage/server/preview",
        data={
            "serverJson": json.dumps(server_payload, ensure_ascii=False),
            "serverParamJson": "[]",
            "locationJson": json.dumps(
                [{**locations[0], "rootPath": legacy_container_dir}]
            ),
        },
    ).json()
    assert preview["success"] is True, preview
    assert f"root {data_dir};" in preview["obj"]["conf"]
    assert legacy_container_dir not in preview["obj"]["conf"]

    saved = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(server_payload, ensure_ascii=False),
            "serverParamJson": "[]",
            "locationJson": json.dumps(locations),
        },
    ).json()
    assert saved["success"] is True, saved
    loaded = client.post("/adminPage/conf/loadConf").json()
    config_text = loaded["obj"]["conf"] + "\n".join(
        item["conf"] for item in loaded["obj"]["fileList"]
    )
    assert f"root {data_dir};" in config_text
    assert str(data_local).replace("\\", "/") not in config_text

    deleted = client.post("/api/www/del", data={"id": by_dir[nginx_dir]["id"]}).json()
    assert deleted["success"] is True, deleted
    assert not nginx_local.exists()


def test_host_mode_startup_migrates_legacy_static_paths(
    host_mode, monkeypatch: pytest.MonkeyPatch
) -> None:  # noqa: ANN001
    client, root, _fake = host_mode
    settings = client.app.state.settings
    data_local = settings.home / "www" / "legacy-site"
    data_local.mkdir(parents=True, exist_ok=True)
    (data_local / www_service.MANAGED_MARKER).write_text("managed", encoding="utf-8")
    (data_local / "index.html").write_text("legacy", encoding="utf-8")
    nginx_local = root / "etc" / "nginx" / "html" / "legacy-html"
    nginx_local.mkdir(parents=True, exist_ok=True)
    (nginx_local / www_service.MANAGED_MARKER).write_text("managed", encoding="utf-8")
    (nginx_local / "index.html").write_text("legacy-nginx", encoding="utf-8")
    data_legacy = str(data_local).replace("\\", "/")
    nginx_legacy = str(nginx_local).replace("\\", "/")

    with client.app.state.db.connect() as conn:
        conn.execute(
            insert(T.www).values(id="www-legacy", dir=data_legacy, descr="legacy data")
        )
        conn.execute(
            insert(T.www).values(id="www-nginx", dir=nginx_legacy, descr="legacy nginx")
        )
        conn.execute(
            insert(T.location).values(
                id="loc-legacy",
                server_id="srv-legacy-static",
                path="/",
                type="1",
                root_path=data_legacy,
                root_type="root",
                root_page="index.html",
            )
        )
        conn.execute(
            insert(T.location).values(
                id="loc-nginx",
                server_id="srv-legacy-static",
                path="/nginx",
                type="1",
                root_path=nginx_legacy,
                root_type="root",
            )
        )

    monkeypatch.setenv("NGINXWEBUI_HOST_DATA_DIR", "/srv/nginxwebui/data")
    second_app = create_app(settings, init_admin="admin", init_pass="Admin123456")
    second_app.state.db.close()

    with client.app.state.db.connect() as conn:
        www_rows = {row["id"]: row for row in conn.execute(select(T.www)).mappings()}
        location_rows = {
            row["id"]: row for row in conn.execute(select(T.location)).mappings()
        }
    assert www_rows["www-legacy"]["dir"] == "/srv/nginxwebui/data/www/legacy-site"
    assert www_rows["www-nginx"]["dir"] == "/etc/nginx/html/legacy-html"
    assert location_rows["loc-legacy"]["root_path"] == "/srv/nginxwebui/data/www/legacy-site"
    assert location_rows["loc-nginx"]["root_path"] == "/etc/nginx/html/legacy-html"

    listed = client.post("/api/www/getList").json()
    assert listed["success"] is True
    by_id = {row["id"]: row for row in listed["obj"]}
    assert by_id["www-legacy"]["packageStatus"] == "uploaded"
    assert by_id["www-nginx"]["packageStatus"] == "uploaded"
