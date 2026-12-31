"""证书：指定本地路径 / 上传 / 下载 / acme-dns / 签发（打桩）。"""

from __future__ import annotations

import json
import zipfile
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

from app import dbops
from app import tables as T
from app.services import cert as cert_service


def _write_test_cert(pem_path: Path, key_path: Path, domain: str = "test.local") -> None:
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


def test_manual_upload_and_download(auth_client: TestClient, tmp_path: Path) -> None:
    client = auth_client

    page = client.post("/api/cert/getPage", data={"current": 1, "limit": 10}).json()["obj"]
    assert page["count"] == 0

    pem = tmp_path / "site.pem"
    key = tmp_path / "site.key"
    _write_test_cert(pem, key)

    parsed = client.post(
        "/adminPage/cert/parseDomains",
        files={"file": ("site.pem", pem.read_bytes(), "application/x-pem-file")},
    ).json()
    assert parsed["success"] is True
    assert parsed["obj"] == ["test.local"]

    saved = client.post(
        "/api/cert/addOver",
        data={
            "domain": "",
            "descr": "生产主站证书",
            "type": "1",
            "encryption": "RSA",
            "pem": str(pem),
            "key": str(key),
        },
    ).json()
    assert saved["success"] is True
    row = saved["obj"]
    cert_id = row["id"]
    assert row["domain"] == "test.local"
    assert row["descr"] == "生产主站证书"
    assert "cert/test.local" in row["pem"].replace("\\", "/")
    assert isinstance(row["endTime"], int) and row["endTime"] > row["makeTime"]

    # 域名重复
    duplicate = client.post(
        "/api/cert/addOver",
        data={"domain": "test.local", "type": "1", "pem": str(pem), "key": str(key)},
    ).json()
    assert duplicate["success"] is False
    assert "重复" in duplicate["msg"]

    # 下载 zip
    download = client.get(f"/adminPage/cert/download?id={cert_id}")
    assert download.status_code == 200
    with zipfile.ZipFile(BytesIO(download.content)) as archive:
        assert sorted(archive.namelist()) == ["site.key", "site.pem"]

    # 删除时证书文件一并清掉
    assert client.post("/api/cert/del", data={"id": cert_id}).json()["success"]
    assert client.post("/api/cert/getPage", data={"current": 1, "limit": 10}).json()["obj"]["count"] == 0
    assert not Path(row["pem"]).exists()


def test_local_path_cert_validation(auth_client: TestClient, tmp_path: Path) -> None:
    """指定本地路径：文件不存在 / 非证书 / 证书私钥不匹配都要拒绝。"""
    client = auth_client

    missing = client.post(
        "/api/cert/addOver",
        data={
            "domain": "missing.local",
            "type": "1",
            "pem": str(tmp_path / "no.pem"),
            "key": str(tmp_path / "no.key"),
        },
    ).json()
    assert missing["success"] is False
    assert "不存在" in missing["msg"]

    garbage = tmp_path / "garbage.pem"
    garbage.write_text("not a certificate", encoding="utf-8")
    gkey = tmp_path / "garbage.key"
    _write_test_cert(tmp_path / "g.pem", gkey, "garbage.local")
    bad_parse = client.post(
        "/api/cert/addOver",
        data={"domain": "garbage.local", "type": "1", "pem": str(garbage), "key": str(gkey)},
    ).json()
    assert bad_parse["success"] is False
    assert "无法解析" in bad_parse["msg"]

    pem = tmp_path / "pair.pem"
    key = tmp_path / "pair.key"
    other_key = tmp_path / "other.key"
    _write_test_cert(pem, key, "pair.local")
    _write_test_cert(tmp_path / "other.pem", other_key, "pair.local")
    mismatch = client.post(
        "/api/cert/addOver",
        data={"domain": "pair.local", "type": "1", "pem": str(pem), "key": str(other_key)},
    ).json()
    assert mismatch["success"] is False
    assert "不匹配" in mismatch["msg"]

    pem2 = tmp_path / "ok.pem"
    key2 = tmp_path / "ok.key"
    _write_test_cert(pem2, key2, "ok.local")
    saved = client.post(
        "/api/cert/addOver",
        data={"domain": "ok.local", "type": "1", "pem": str(pem2), "key": str(key2)},
    ).json()
    assert saved["success"] is True
    assert saved["obj"]["endTime"] > saved["obj"]["makeTime"]


def test_domain_normalized_and_dedup(auth_client: TestClient, tmp_path: Path) -> None:
    client = auth_client
    pem = tmp_path / "norm.pem"
    key = tmp_path / "norm.key"
    _write_test_cert(pem, key, "norm.local")
    first = client.post(
        "/api/cert/addOver",
        data={"domain": " Norm.Local , www.norm.local ", "type": "1", "pem": str(pem), "key": str(key)},
    ).json()
    assert first["success"] is True
    assert first["obj"]["domain"] == "norm.local,www.norm.local"
    # 顺序 / 大小写 / 空格不同也算重复
    dup = client.post(
        "/api/cert/addOver",
        data={"domain": "www.norm.local,norm.local", "type": "1", "pem": str(pem), "key": str(key)},
    ).json()
    assert dup["success"] is False
    assert "重复" in dup["msg"]


def test_parse_domains_from_path(auth_client: TestClient, tmp_path: Path) -> None:
    """指定本地路径表单的解析按钮走 path 参数。"""
    client = auth_client
    pem = tmp_path / "parse.pem"
    key = tmp_path / "parse.key"
    _write_test_cert(pem, key, "parse.local")
    result = client.post("/adminPage/cert/parseDomains", data={"path": str(pem)}).json()
    assert result["success"] is True
    assert result["obj"] == ["parse.local"]
    missing = client.post("/adminPage/cert/parseDomains", data={"path": str(tmp_path / "no.pem")}).json()
    assert missing["success"] is False


def test_apply_guards_and_error_as_business(auth_client: TestClient, tmp_path: Path, monkeypatch) -> None:
    client = auth_client
    monkeypatch.setattr("app.services.cert.platform.system", lambda: "Linux")
    pem = tmp_path / "guard.pem"
    key = tmp_path / "guard.key"
    _write_test_cert(pem, key, "guard.local")
    local = client.post(
        "/api/cert/addOver",
        data={"domain": "guard.local", "type": "1", "pem": str(pem), "key": str(key)},
    ).json()["obj"]
    result = client.post("/api/cert/apply", data={"id": local["id"], "type": "issue"}).json()
    assert result["success"] is False
    assert "无需签发" in result["msg"]

    bad = client.post(
        "/api/cert/addOver",
        data={"domain": "..bad", "type": "0", "dnsType": "ali"},
    ).json()["obj"]
    result = client.post("/api/cert/apply", data={"id": bad["id"], "type": "issue"}).json()
    assert result["success"] is False
    assert "格式" in result["msg"]


def test_delete_blocked_when_referenced(auth_client: TestClient, tmp_path: Path) -> None:
    client = auth_client
    pem = tmp_path / "ref.pem"
    key = tmp_path / "ref.key"
    _write_test_cert(pem, key, "ref.local")
    saved = client.post(
        "/api/cert/addOver",
        data={"domain": "ref.local", "type": "1", "pem": str(pem), "key": str(key)},
    ).json()["obj"]
    with client.app.state.db.connect() as conn:
        server_id = dbops.insert_row(
            conn,
            T.server,
            {
                "server_name": "use.local",
                "listen": "80",
                "proxy_type": "0",
                "enable": "true",
                "pem": saved["pem"],
                "key": saved["key"],
            },
        )
    blocked = client.post("/api/cert/del", data={"id": saved["id"]}).json()
    assert blocked["success"] is False
    assert "使用" in blocked["msg"]
    with client.app.state.db.connect() as conn:
        dbops.delete_by_id(conn, T.server, server_id)
    assert client.post("/api/cert/del", data={"id": saved["id"]}).json()["success"]


def test_list_hides_dns_secrets(auth_client: TestClient) -> None:
    client = auth_client
    client.post(
        "/api/cert/addOver",
        data={"domain": "secret.local", "type": "0", "dnsType": "ali", "aliKey": "k", "aliSecret": "s"},
    )
    record = client.post("/api/cert/getPage", data={"current": 1, "limit": 10}).json()["obj"]["records"][0]
    assert "aliSecret" not in record
    assert "aliKey" not in record
    detail = client.post("/adminPage/cert/detail", data={"id": record["id"]}).json()["obj"]
    assert detail["aliSecret"] == "s"


def test_auto_renew_tick_selects_due(auth_client: TestClient, monkeypatch) -> None:
    client = auth_client
    monkeypatch.setattr("app.services.cert.platform.system", lambda: "Linux")
    calls: list[str] = []
    monkeypatch.setattr(
        cert_service, "apply", lambda conn, settings, id_, type_: (calls.append(id_) or True, "ok")
    )
    now = dbops.now_ms()
    day = 24 * 3600 * 1000
    with client.app.state.db.connect() as conn:
        due = dbops.insert_row(
            conn, T.cert, {"domain": "due.local", "type": "0", "auto_renew": "1", "end_time": str(now + 10 * day)}
        )
        dbops.insert_row(
            conn, T.cert, {"domain": "far.local", "type": "0", "auto_renew": "1", "end_time": str(now + 60 * day)}
        )
        dbops.insert_row(
            conn, T.cert, {"domain": "off.local", "type": "0", "auto_renew": "0", "end_time": str(now + 10 * day)}
        )
        dbops.insert_row(
            conn, T.cert, {"domain": "local.local", "type": "1", "auto_renew": "1", "end_time": str(now + 10 * day)}
        )
        results = cert_service.auto_renew_tick(conn, client.app.state.settings)
    assert [domain for domain, _, _ in results] == ["due.local"]
    assert calls == [due]


def test_apply_stores_real_end_time(auth_client: TestClient, tmp_path: Path, monkeypatch) -> None:
    client = auth_client
    monkeypatch.setattr("app.services.cert.platform.system", lambda: "Linux")
    pem = tmp_path / "real.pem"
    key = tmp_path / "real.key"
    _write_test_cert(pem, key, "real.local")
    saved = client.post(
        "/api/cert/addOver", data={"domain": "real.local", "type": "0", "dnsType": "ali"}
    ).json()["obj"]
    monkeypatch.setattr(
        "app.services.cert._run_acme",
        lambda args, env, timeout=180: (
            0,
            f"Your cert is in: {pem}\nYour cert key is in: {key}\nAnd the full-chain cert is in: {pem}\n",
        ),
    )
    assert client.post("/api/cert/apply", data={"id": saved["id"], "type": "issue"}).json()["success"]
    detail = client.post("/adminPage/cert/detail", data={"id": saved["id"]}).json()["obj"]
    times = cert_service._cert_times(str(pem))
    assert times is not None
    assert detail["endTime"] == times[1]


def test_upload_cert_files(auth_client: TestClient, tmp_path: Path) -> None:
    """证书页上传 pem/key：先经 main/upload 落临时目录，再由 cert/addOver 移到 cert/域名。"""
    client = auth_client
    pem = tmp_path / "upload.pem"
    key = tmp_path / "upload.key"
    _write_test_cert(pem, key, "upload.local")

    uploaded_pem = client.post(
        "/adminPage/main/upload",
        files={"file": ("upload.pem", pem.read_bytes(), "application/x-pem-file")},
    ).json()
    uploaded_key = client.post(
        "/adminPage/main/upload",
        files={"file": ("upload.key", key.read_bytes(), "application/octet-stream")},
    ).json()
    assert uploaded_pem["success"] is True and Path(uploaded_pem["obj"]).is_file()
    assert uploaded_key["success"] is True and Path(uploaded_key["obj"]).is_file()

    saved = client.post(
        "/api/cert/addOver",
        data={
            "domain": "upload.local",
            "type": "1",
            "source": "upload",
            "pem": uploaded_pem["obj"],
            "key": uploaded_key["obj"],
        },
    ).json()
    assert saved["success"] is True
    row = saved["obj"]
    assert "cert/upload.local" in row["pem"].replace("\\", "/")
    assert isinstance(row["endTime"], int)

    assert client.post("/api/cert/del", data={"id": row["id"]}).json()["success"]


def test_acme_dns_txt_value(auth_client: TestClient, monkeypatch) -> None:  # noqa: ANN001
    client = auth_client
    saved = client.post(
        "/api/cert/addOver",
        data={"domain": "demo.local", "type": "2", "encryption": "RSA"},
    ).json()
    assert saved["success"] is True
    cert_id = saved["obj"]["id"]

    class FakeResponse:
        def json(self):
            return {
                "username": "u1",
                "password": "p1",
                "fulldomain": "abc123.acme-dns.io",
                "subdomain": "abc123",
            }

    monkeypatch.setattr("app.services.cert.httpx.post", lambda *a, **k: FakeResponse())
    codes = client.post("/adminPage/cert/getTxtValue", data={"id": cert_id}).json()
    assert codes["success"] is True
    assert codes["obj"][0]["domain"] == "_acme-challenge.demo.local"
    assert codes["obj"][0]["type"] == "CNAME"
    assert codes["obj"][0]["value"] == "abc123.acme-dns.io"


def test_apply_requires_linux(auth_client: TestClient) -> None:
    client = auth_client
    saved = client.post(
        "/api/cert/addOver",
        data={"domain": "apply.local", "type": "0", "dnsType": "ali", "aliKey": "k", "aliSecret": "s"},
    ).json()
    cert_id = saved["obj"]["id"]

    result = client.post("/api/cert/apply", data={"id": cert_id, "type": "issue"}).json()
    assert result["success"] is False
    assert "Linux" in result["msg"]


def test_apply_success_on_linux(auth_client: TestClient, monkeypatch) -> None:  # noqa: ANN001
    client = auth_client
    saved = client.post(
        "/api/cert/addOver",
        data={"domain": "apply.local", "type": "0", "dnsType": "ali", "aliKey": "k", "aliSecret": "s"},
    ).json()
    cert_id = saved["obj"]["id"]

    monkeypatch.setattr("app.services.cert.platform.system", lambda: "Linux")
    monkeypatch.setattr(
        "app.services.cert._run_acme",
        lambda args, env, timeout=180: (
            0,
            "Your cert is in: /home/nw/cert/apply.local/cert.pem\n"
            "Your cert key is in: /home/nw/cert/apply.local/cert.key\n"
            "And the full-chain cert is in: /home/nw/cert/apply.local/fullchain.pem\n",
        ),
    )

    result = client.post("/api/cert/apply", data={"id": cert_id, "type": "issue"}).json()
    assert result["success"] is True, result

    detail = client.post("/adminPage/cert/detail", data={"id": cert_id}).json()["obj"]
    assert detail["pem"].endswith("fullchain.pem")
    assert detail["makeTime"] > 0

    # 列表里 type != 1 的证书按 90 天推算到期时间
    page = client.post("/api/cert/getPage", data={"current": 1, "limit": 10}).json()["obj"]
    record = page["records"][0]
    assert record["endTime"] == record["makeTime"] + 90 * 24 * 3600 * 1000


def test_cert_page_reports_missing_and_invalid_files(auth_client: TestClient, tmp_path: Path) -> None:
    """指定路径证书文件被删除 / 损坏后，列表与详情都要明确标出异常。"""
    client = auth_client
    pem = tmp_path / "health.pem"
    key = tmp_path / "health.key"
    _write_test_cert(pem, key, "health.local")
    saved = client.post(
        "/api/cert/addOver",
        data={"domain": "health.local", "type": "1", "pem": str(pem), "key": str(key)},
    ).json()["obj"]

    page = client.post("/api/cert/getPage", data={"current": 1, "limit": 10}).json()["obj"]
    record = page["records"][0]
    assert record["fileState"] == "ok"
    assert record["fileError"] == ""
    assert isinstance(record["endTime"], int)

    # 文件被移除：不能再显示为正常
    Path(saved["pem"]).unlink()
    record = client.post("/api/cert/getPage", data={"current": 1, "limit": 10}).json()["obj"]["records"][0]
    assert record["fileState"] == "missing"
    assert "不存在" in record["fileError"]
    detail = client.post("/adminPage/cert/detail", data={"id": saved["id"]}).json()["obj"]
    assert detail["fileState"] == "missing"

    # 文件存在但内容损坏：标记为无效
    Path(saved["pem"]).write_text("not a certificate", encoding="utf-8")
    record = client.post("/api/cert/getPage", data={"current": 1, "limit": 10}).json()["obj"]["records"][0]
    assert record["fileState"] == "invalid"
    assert record["fileError"]


def test_missing_cert_blocks_proxy_reference_and_deploy_check(
    auth_client: TestClient, tmp_path: Path
) -> None:
    """证书文件缺失后：代理不能继续保存引用，上线校验在 nginx -t 之前给出明确错误。"""
    client = auth_client
    pem = tmp_path / "proxy-cert.pem"
    key = tmp_path / "proxy-cert.key"
    _write_test_cert(pem, key, "proxy-cert.local")
    cert = client.post(
        "/api/cert/addOver",
        data={"domain": "proxy-cert.local", "type": "1", "pem": str(pem), "key": str(key)},
    ).json()["obj"]

    def server_json(name: str, port: str, server_id: str | None = None) -> str:
        payload = {
            "serverName": name,
            "listen": port,
            "ssl": 1,
            "pem": cert["pem"],
            "key": cert["key"],
            "enable": True,
        }
        if server_id:
            payload["id"] = server_id
        return json.dumps(payload)

    saved = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": server_json("proxy-cert.local", "9443"),
            "serverParamJson": "[]",
            "locationJson": json.dumps([{"path": "/", "type": 0, "value": "http://127.0.0.1:8080/"}]),
        },
    ).json()
    assert saved["success"] is True, saved

    # 模拟证书文件被移除
    Path(cert["pem"]).unlink()

    page = client.post("/api/server/getPage", data={"current": 1, "limit": 10, "keywords": "proxy-cert"}).json()
    server_id = page["obj"]["records"][0]["id"]
    resave = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": server_json("proxy-cert.local", "9443", server_id),
            "serverParamJson": "[]",
            "locationJson": json.dumps([{"path": "/", "type": 0, "value": "http://127.0.0.1:8080/"}]),
        },
    ).json()
    assert resave["success"] is False
    assert "证书" in resave["msg"] and "不存在" in resave["msg"]

    # 也不允许新建代理继续引用这套失效证书
    new_ref = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": server_json("proxy-cert-2.local", "9444"),
            "serverParamJson": "[]",
            "locationJson": json.dumps([{"path": "/", "type": 0, "value": "http://127.0.0.1:8080/"}]),
        },
    ).json()
    assert new_ref["success"] is False
    assert "证书" in new_ref["msg"]

    # 预览同样直接给出证书错误，而不是生成一份看似正常的配置
    preview = client.post(
        "/adminPage/server/preview",
        data={
            "serverJson": server_json("proxy-cert.local", "9443", server_id),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert preview["success"] is False
    assert "证书" in preview["msg"]

    # 上线校验前置检查：在调用 nginx -t 前拦截，并指明缺失文件
    checked = client.post("/adminPage/conf/check", data={"json": ""}).json()
    assert checked["success"] is False
    assert "SSL 证书检查未通过" in checked["msg"]
    assert "proxy-cert" in checked["msg"]
