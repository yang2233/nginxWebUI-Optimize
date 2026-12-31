"""反向代理批量设置证书：仅更新 HTTPS 反向代理，校验证书文件健康。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from app import tables as T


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


def _add_cert(conn, cert_id: str, domain: str, pem: str, key: str) -> None:  # noqa: ANN001
    conn.execute(
        insert(T.cert).values(
            id=cert_id, domain=domain, type="1", pem=pem, key=key
        )
    )


def _add_server(  # noqa: ANN001
    conn,
    server_id: str,
    *,
    proxy_type: str = "0",
    ssl: str = "1",
    name: str = "",
    pem: str | None = None,
    key: str | None = None,
    listen: str = "443",
) -> None:
    conn.execute(
        insert(T.server).values(
            id=server_id,
            server_name=name,
            listen=listen,
            proxy_type=proxy_type,
            ssl=ssl,
            enable="true",
            pem=pem,
            key=key,
            seq=server_id,
        )
    )


def test_batch_set_cert_updates_https_reverse_proxies(auth_client: TestClient, tmp_path: Path) -> None:
    client = auth_client
    pem = tmp_path / "batch.pem"
    key = tmp_path / "batch.key"
    _write_test_cert(pem, key, "batch.local")

    with client.app.state.db.connect() as conn:
        _add_cert(conn, "cert-batch", "batch.local", str(pem), str(key))
        _add_server(conn, "srv-https-a", name="a.local", pem="old/a.pem", key="old/a.key")
        _add_server(conn, "srv-https-b", name="b.local", pem="", key="")
        # HTTP-only：即使遗留了旧证书路径，也不参与批量设置
        _add_server(conn, "srv-http", ssl="0", name="c.local", pem="old/c.pem", key="old/c.key")
        # TCP 代理：不属于反向代理，跳过
        _add_server(
            conn,
            "srv-tcp",
            proxy_type="1",
            ssl="1",
            listen="9000",
            pem="old/tcp.pem",
            key="old/tcp.key",
        )

    response = client.post(
        "/adminPage/server/batchCert",
        data={
            "ids": "srv-https-a,srv-https-b,srv-http,srv-tcp,ghost,srv-https-a",
            "certId": "cert-batch",
        },
    ).json()
    assert response["success"] is True, response
    assert response["obj"] == {"updated": 2, "skipped": 3}

    with client.app.state.db.connect() as conn:
        rows = {str(row["id"]): row for row in conn.execute(select(T.server)).mappings()}
    assert rows["srv-https-a"]["pem"] == str(pem)
    assert rows["srv-https-a"]["key"] == str(key)
    assert rows["srv-https-b"]["pem"] == str(pem)
    assert rows["srv-https-b"]["key"] == str(key)
    # 未开启 HTTPS 与其他类型代理保持不变
    assert rows["srv-http"]["pem"] == "old/c.pem"
    assert rows["srv-http"]["key"] == "old/c.key"
    assert rows["srv-tcp"]["pem"] == "old/tcp.pem"
    assert rows["srv-tcp"]["key"] == "old/tcp.key"


def test_batch_set_cert_rejects_missing_or_invalid_cert(auth_client: TestClient, tmp_path: Path) -> None:
    client = auth_client
    missing_pem = tmp_path / "missing.pem"
    missing_key = tmp_path / "missing.key"
    invalid_pem = tmp_path / "invalid.pem"
    invalid_key = tmp_path / "invalid.key"
    invalid_pem.write_text("not a certificate", encoding="utf-8")
    invalid_key.write_text("not a private key", encoding="utf-8")

    with client.app.state.db.connect() as conn:
        _add_cert(conn, "cert-missing", "missing.local", str(missing_pem), str(missing_key))
        _add_cert(conn, "cert-invalid", "invalid.local", str(invalid_pem), str(invalid_key))
        _add_server(conn, "srv-https", name="a.local", pem="old/a.pem", key="old/a.key")

    for cert_id, keyword in (("cert-missing", "缺失"), ("cert-invalid", "无效")):
        response = client.post(
            "/adminPage/server/batchCert",
            data={"ids": "srv-https", "certId": cert_id},
        ).json()
        assert response["success"] is False
        assert keyword in response["msg"], response

    # 证书不可用时不得产生任何部分更新
    with client.app.state.db.connect() as conn:
        row = conn.execute(select(T.server).where(T.server.c.id == "srv-https")).mappings().one()
    assert row["pem"] == "old/a.pem"
    assert row["key"] == "old/a.key"


def test_batch_set_cert_guards_selection(auth_client: TestClient, tmp_path: Path) -> None:
    client = auth_client
    pem = tmp_path / "guard.pem"
    key = tmp_path / "guard.key"
    _write_test_cert(pem, key, "guard.local")

    with client.app.state.db.connect() as conn:
        _add_cert(conn, "cert-guard", "guard.local", str(pem), str(key))
        _add_server(conn, "srv-http", ssl="0", name="http.local", listen="80", pem="old/http.pem", key="old/http.key")
        _add_server(conn, "srv-tcp", proxy_type="1", ssl="0", name="", listen="9000")

    empty = client.post(
        "/adminPage/server/batchCert", data={"ids": "", "certId": "cert-guard"}
    ).json()
    assert empty["success"] is False
    assert "请选择" in empty["msg"]

    no_https = client.post(
        "/adminPage/server/batchCert",
        data={"ids": "srv-http,srv-tcp", "certId": "cert-guard"},
    ).json()
    assert no_https["success"] is False
    assert "未开启 HTTPS" in no_https["msg"]

    no_cert = client.post(
        "/adminPage/server/batchCert",
        data={"ids": "srv-http", "certId": "cert-ghost"},
    ).json()
    assert no_cert["success"] is False
    assert "证书不存在" in no_cert["msg"]

    missing_server = client.post(
        "/adminPage/server/batchCert",
        data={"ids": "srv-ghost", "certId": "cert-guard"},
    ).json()
    assert missing_server["success"] is False
    assert "不存在" in missing_server["msg"]

    with client.app.state.db.connect() as conn:
        row = conn.execute(select(T.server).where(T.server.c.id == "srv-http")).mappings().one()
    assert row["pem"] == "old/http.pem"
    assert row["key"] == "old/http.key"
