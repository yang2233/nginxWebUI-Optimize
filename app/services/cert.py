"""证书：列表 / 指定本地路径 / 上传 / acme.sh 签发与续签。"""

from __future__ import annotations

import io
import os
import platform
import re
import shutil
import threading
import zipfile
from datetime import timezone
from pathlib import Path
from typing import Any, Iterable
from uuid import uuid4

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.x509.oid import NameOID
from sqlalchemy import and_, func, select
from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..config import Settings
from ..jsonutil import camel, to_dict
from ..repo import Repo
from ..serialize import row_to_json
from . import host_env
from . import settings as settings_service

RESOURCES = Path(__file__).resolve().parent.parent / "resources"

MSG_NAME_REPEAT = "证书域名重复"
MSG_LINUX_ONLY = "证书操作只能在Linux下进行"
MSG_NO_DNS = "该证书还未设置DNS服务商信息"
MSG_BUSY = "另一个申请进程正在进行，请稍后再申请"
MSG_NO_RECORD = "请先获取DNS记录"
MSG_GET_RECORD_FAIL = "获取DNS记录失败"
MSG_DOMAIN_EMPTY = "域名为空"

ACME_DNS_AUTH = "http://auth.nginxwebui.cn"
ACME_SERVER = "letsencrypt"

DNS_NAME = {
    "ali": "dns_ali",
    "dp": "dns_dp",
    "tencent": "dns_tencent",
    "cf": "dns_cf",
    "cfToken": "dns_cf",
    "gd": "dns_gd",
    "hw": "dns_huaweicloud",
    "aws": "dns_aws",
    "ipv64": "dns_ipv64",
}

_DOMAIN_RE = re.compile(r"^[A-Za-z0-9*][A-Za-z0-9.\-*]*$")
_apply_lock = threading.Lock()
_applying = False

#: 列表接口不返回的 DNS 凭证列（编辑弹窗走 detail 取全量）
CERT_SECRET_COLUMNS = {
    "ali_key", "ali_secret", "dp_id", "dp_key", "tencent_secret_id", "tencent_secret_key",
    "cf_email", "cf_key", "cf_token", "cf_account_id", "cf_zone_id",
    "gd_key", "gd_secret", "hw_username", "hw_password", "hw_domain_name",
    "aws_access_key_id", "aws_secret_access_key", "ipv64_token",
}

#: 自动续签提前量：到期前 30 天开始尝试续签
AUTO_RENEW_THRESHOLD_DAYS = 30


class CertError(Exception):
    pass


#: 反向代理上传证书时允许的文件后缀
CERT_SUFFIXES = {".pem", ".crt", ".cer", ".key"}
MAX_CERT_FILE_BYTES = 2 * 1024 * 1024
_CERT_NAME_RE = re.compile(r"[^0-9A-Za-z._-]+")


class CertFileError(CertError):
    """上传文件不合法（后缀 / 大小 / 空文件）。"""


def save_cert_file(settings: Settings, filename: str, data: bytes) -> str:
    """把上传的证书/私钥保存到 ``<home>/cert``，返回可直接写进配置的路径。"""
    name = Path(str(filename or "").replace("\\", "/")).name
    suffix = Path(name).suffix.lower()
    if suffix not in CERT_SUFFIXES:
        raise CertFileError("只支持 pem / crt / cer / key 文件")
    if not data:
        raise CertFileError("文件内容为空")
    if len(data) > MAX_CERT_FILE_BYTES:
        raise CertFileError("证书文件不能超过 2 MB")

    stem = _CERT_NAME_RE.sub("_", Path(name).stem)[:60] or "cert"
    target_dir = settings.cert_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{stem}-{uuid4().hex[:8]}{suffix}"
    target.write_bytes(data)
    return _cert_host_path(target, settings)


def list_cert_files(settings: Settings) -> list[dict[str, Any]]:
    """列出证书目录下的证书/私钥文件，按修改时间倒序。"""
    directory = settings.cert_dir
    if not directory.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for path in directory.iterdir():
        if not path.is_file() or path.suffix.lower() not in CERT_SUFFIXES:
            continue
        stat = path.stat()
        items.append(
            {
                "name": path.name,
                "path": _cert_host_path(path, settings),
                "size": stat.st_size,
                "mtime": int(stat.st_mtime * 1000),
            }
        )
    items.sort(key=lambda item: int(item["mtime"]), reverse=True)
    return items


# ---------------------------------------------------------------- 证书与私钥校验
class CertPairError(CertFileError):
    """证书或私钥不合法（无法解析 / 带密码 / 两者不匹配）。"""


def _check_cert_and_key(cert_data: bytes, key_data: bytes) -> None:
    """证书与私钥都要能解析，且必须是同一对（否则 nginx 起不来）。"""
    cert = _load_certificate(cert_data)
    if cert is None:
        raise CertPairError("证书文件无法解析，请确认是 pem / crt 格式的证书")

    try:
        private_key = serialization.load_pem_private_key(key_data, password=None)
    except TypeError as exc:
        raise CertPairError("暂不支持带密码的私钥，请先导出无密码的 key") from exc
    except ValueError as exc:
        raise CertPairError("key 文件无法解析，请确认是 PEM 格式的私钥") from exc

    cert_public = cert.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    key_public = private_key.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    if cert_public != key_public:
        raise CertPairError("证书和私钥不匹配，请确认两个文件是同一套")


# ---------------------------------------------------------------- 初始化
def ensure_acme(settings: Settings) -> None:
    target = settings.acme_dir / "acme.sh"
    if target.exists():
        return
    settings.acme_dir.mkdir(parents=True, exist_ok=True)
    archive = RESOURCES / "acme.zip"
    if archive.is_file():
        with zipfile.ZipFile(archive) as zip_file:
            zip_file.extractall(settings.acme_dir)


# ---------------------------------------------------------------- 查询
def page(
    conn: Connection,
    curr: int,
    limit: int,
    keywords: str | None,
    settings: Settings | None = None,
) -> dict:
    clause = T.cert.c.domain.like(f"%{keywords.strip()}%") if keywords else None
    count_stmt = select(func.count()).select_from(T.cert)
    rows_stmt = select(T.cert).order_by(T.cert.c.id.desc()).limit(limit).offset((curr - 1) * limit)
    if clause is not None:
        count_stmt = count_stmt.where(clause)
        rows_stmt = rows_stmt.where(clause)

    total = conn.execute(count_stmt).scalar_one()
    records = []
    for row in conn.execute(rows_stmt).mappings():
        item = row_to_json("cert", dict(row))
        # 优先用证书真实到期时间；解析不到时才按签发时间 + 90 天推算
        if not item.get("endTime") and item.get("makeTime") and item.get("type") != 1:
            item["endTime"] = int(item["makeTime"]) + 90 * 24 * 60 * 60 * 1000
        if item.get("type") == 1 and not item.get("source"):
            if settings is not None:
                item["source"] = "upload" if _in_cert_dir(item.get("pem"), settings) else "local"
            else:
                item["source"] = "local"
        health = file_health(item.get("pem"), item.get("key"), settings)
        item["fileState"] = health["state"]
        item["fileError"] = health["error"]
        if health["state"] == "ok":
            if health.get("endTime"):
                item["endTime"] = health["endTime"]
            if health.get("makeTime"):
                item["makeTime"] = health["makeTime"]
        for column in CERT_SECRET_COLUMNS:
            item.pop(camel(column), None)
        records.append(item)

    return {"count": total, "curr": curr, "limit": limit, "records": records}


def detail(conn: Connection, id_: str, settings: Settings | None = None) -> dict | None:
    row = Repo(conn).by_id(T.cert, id_)
    if row is None:
        return None
    item = row_to_json("cert", row)
    health = file_health(item.get("pem"), item.get("key"), settings)
    item["fileState"] = health["state"]
    item["fileError"] = health["error"]
    if health["state"] == "ok":
        if health.get("endTime"):
            item["endTime"] = health["endTime"]
        if health.get("makeTime"):
            item["makeTime"] = health["makeTime"]
    return item


def _norm_domain(text: Any) -> str:
    """域名规范化：逗号/空白分隔、小写、去尾点、去重，保持顺序。"""
    parts = [part.strip().lower().rstrip(".") for part in re.split(r"[,\s]+", str(text or ""))]
    result: list[str] = []
    for part in parts:
        if part and part not in result:
            result.append(part)
    return ",".join(result)


def _domain_key(text: Any) -> frozenset[str]:
    """查重键：忽略顺序与写法差异，只比域名集合。"""
    return frozenset(part for part in _norm_domain(text).split(",") if part)


def _count_by_domain(conn: Connection, domain: str, exclude_id: str | None = None) -> int:
    key = _domain_key(domain)
    count = 0
    for row in Repo(conn).all(T.cert):
        if exclude_id and str(row.get("id")) == exclude_id:
            continue
        if _domain_key(row.get("domain")) == key:
            count += 1
    return count


# ---------------------------------------------------------------- 保存
def _cert_times(pem_path: str) -> tuple[int, int] | None:
    try:
        cert = x509.load_pem_x509_certificate(Path(pem_path).read_bytes())
    except (OSError, ValueError):
        return None

    try:
        start = cert.not_valid_before_utc
        end = cert.not_valid_after_utc
    except AttributeError:  # 旧版 cryptography
        start = cert.not_valid_before.replace(tzinfo=timezone.utc)
        end = cert.not_valid_after.replace(tzinfo=timezone.utc)
    return int(start.timestamp() * 1000), int(end.timestamp() * 1000)


def _host_local(path: str | Path, settings: Settings | None = None) -> Path:
    """把证书路径解析为本进程可读的本地路径。

    宿主直连模式下同时支持宿主机路径（映射到 /host 挂载）与容器数据目录路径；
    指向数据目录的宿主机路径会按挂载源映射回容器内路径，便于校验、下载与删除。
    """
    if host_env.enabled(settings):
        return host_env.app_local_path(str(path), settings)
    return Path(path)


def _cert_host_path(path: str | Path, settings: Settings | None = None) -> str:
    """入库 / 生成配置用的证书路径：宿主机直连模式下转为宿主机可见路径。"""
    text = str(path or "").replace("\\", "/")
    if host_env.enabled(settings):
        return host_env.app_host_path(text, settings)
    return text


def _local_cert_file(path: str | Path, settings: Settings | None = None) -> Path:
    """找到证书文件在容器内可读的位置；宿主机路径与容器数据路径都可识别。"""
    local = _host_local(path, settings)
    if local.is_file():
        return local
    direct = Path(str(path))
    if direct != local and direct.is_file():
        return direct
    return local


def _in_cert_dir(path: str | Path | None, settings: Settings | None) -> bool:
    """判断证书路径是否位于服务数据目录的 cert 下（用于上传来源判断与删除文件）。"""
    if not path or settings is None:
        return False
    try:
        return _host_local(path, settings).is_relative_to(settings.cert_dir)
    except (OSError, ValueError):
        return False


def _compare_cert_path(value: Any, settings: Settings | None = None) -> str:
    """比较证书引用时使用同一套路径（兼容历史容器路径与新宿主机路径）。"""
    text = str(value or "").strip().replace("\\", "/")
    if text and host_env.enabled(settings):
        return host_env.app_host_path(text, settings)
    return text


def file_health(pem: Any, key: Any, settings: Settings | None = None) -> dict[str, Any]:
    """检查证书文件是否可用：ok / pending / missing / invalid。

    - pending：尚未签发或上传（pem/key 都为空），属于正常的待处理状态；
    - missing：pem/key 不完整，或任一文件不存在；
    - invalid：文件存在但无法解析，或证书与私钥不是同一套；
    - ok：文件齐全且证书与私钥匹配，同时返回证书实际起止时间。
    """
    pem_text = str(pem or "").strip()
    key_text = str(key or "").strip()
    if not pem_text and not key_text:
        return {"state": "pending", "error": ""}
    if not pem_text:
        return {"state": "missing", "error": "未填写证书路径"}
    if not key_text:
        return {"state": "missing", "error": "未填写私钥路径"}

    pem_local = _local_cert_file(pem_text, settings)
    key_local = _local_cert_file(key_text, settings)
    missing: list[str] = []
    if not pem_local.is_file():
        missing.append(f"证书文件不存在：{pem_text}")
    if not key_local.is_file():
        missing.append(f"私钥文件不存在：{key_text}")
    if missing:
        return {"state": "missing", "error": "；".join(missing)}

    try:
        _check_cert_and_key(pem_local.read_bytes(), key_local.read_bytes())
    except Exception as exc:  # noqa: BLE001 - 证书解析异常统一视为文件无效，避免拖垮列表接口
        return {"state": "invalid", "error": str(exc) or "证书或私钥无法解析或互不匹配"}

    result: dict[str, Any] = {"state": "ok", "error": ""}
    times = _cert_times(str(pem_local))
    if times:
        result["makeTime"], result["endTime"] = times
    return result


def reference_health(
    conn: Connection, pem: Any, key: Any, settings: Settings | None = None
) -> dict[str, Any] | None:
    """若 pem/key 对应证书管理中的记录，返回该记录的文件健康状态；找不到返回 None。"""
    target = {_compare_cert_path(item, settings) for item in (pem, key)}
    target.discard("")
    if not target:
        return None
    for row in Repo(conn).all(T.cert):
        row_paths = {
            _compare_cert_path(row.get(field), settings) for field in ("pem", "key")
        }
        row_paths.discard("")
        if row_paths and row_paths == target:
            health = file_health(row.get("pem"), row.get("key"), settings)
            health["certId"] = str(row.get("id") or "")
            return health
    return None


_CONFIG_CERT_LINE_RE = re.compile(r"(?mi)^[ \t]*(ssl_certificate|ssl_certificate_key)[ \t]+([^;]+);")


def preflight_config(texts: Iterable[str], settings: Settings | None = None) -> list[str]:
    """上线校验前置检查：生成配置引用的证书 / 私钥文件必须存在且可读。"""
    issues: list[str] = []
    seen: set[tuple[str, str]] = set()
    for text in texts:
        for directive, raw in _CONFIG_CERT_LINE_RE.findall(text or ""):
            value = raw.strip().strip('"').strip("'")
            if not value or "$" in value or not Path(value).is_absolute():
                continue
            local = _local_cert_file(value, settings)
            readable = False
            try:
                readable = local.is_file() and local.stat().st_size > 0
                if readable:
                    with local.open("rb"):
                        pass
            except OSError:
                readable = False
            if readable:
                continue
            key = (directive, value)
            if key in seen:
                continue
            seen.add(key)
            label = "证书" if directive == "ssl_certificate" else "私钥"
            issues.append(f"{label}文件不存在或不可读：{value}")
    return issues


def _load_certificate(data: bytes) -> x509.Certificate | None:
    for loader in (x509.load_pem_x509_certificate, x509.load_der_x509_certificate):
        try:
            return loader(data)
        except ValueError:
            continue
    return None


def _certificate_domains(cert: x509.Certificate) -> list[str]:
    names: list[str] = []
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        names.extend(san.get_values_for_type(x509.DNSName))
    except x509.ExtensionNotFound:
        pass
    for attribute in cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME):
        value = str(attribute.value)
        if value:
            names.append(value)

    result: list[str] = []
    seen: set[str] = set()
    for name in names:
        value = str(name).strip().lower().rstrip(".")
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def domains_from_bytes(data: bytes) -> list[str]:
    cert = _load_certificate(data)
    return _certificate_domains(cert) if cert is not None else []


def domains_from_path(path: str, settings: Settings | None = None) -> list[str]:
    try:
        return domains_from_bytes(_host_local(path, settings).read_bytes())
    except OSError:
        return []


def _move_from_temp(settings: Settings, path: str, target_dir: Path) -> str:
    source = Path(path)
    if not source.is_file():
        return path
    target_dir.mkdir(parents=True, exist_ok=True)
    destination = target_dir / source.name
    shutil.move(str(source), str(destination))
    return str(destination).replace("\\", "/")


def save(
    conn: Connection,
    settings: Settings,
    cert: dict,
) -> dict:
    data = to_dict(cert)

    existing = Repo(conn).by_id(T.cert, str(data["id"])) if data.get("id") else None
    if data.get("type") is None and existing is not None:
        data["type"] = existing.get("type")
    if not data.get("domain") and existing is not None:
        data["domain"] = existing.get("domain")

    domain = _norm_domain(data.get("domain"))
    data["domain"] = domain
    is_local = int(str(data.get("type") or 0)) == 1
    # 域名为空时先从 pem 解析（查重与落盘目录都依赖它）
    if is_local and not domain and data.get("pem"):
        domain = _norm_domain(",".join(domains_from_path(str(data["pem"]), settings)))
        data["domain"] = domain
    if not domain:
        raise CertError(MSG_DOMAIN_EMPTY)
    if _count_by_domain(conn, domain, str(data["id"]) if data.get("id") else None) > 0:
        raise CertError(MSG_NAME_REPEAT)

    if is_local:
        if not data.get("source"):
            data["source"] = "local"
        target = settings.cert_dir / domain
        if os.name == "nt":
            target = Path(str(target).replace("*", "_"))

        import tempfile

        temp_dirs = {
            str(Path(tempfile.gettempdir()).resolve()).replace("\\", "/"),
            str(Path(settings.temp_dir).resolve()).replace("\\", "/"),
        }
        for field in ("key", "pem"):
            value = str(data.get(field) or "")
            normalized = value.replace("\\", "/")
            if value and any(temp_dir in normalized for temp_dir in temp_dirs):
                data[field] = _move_from_temp(settings, value, target)

        # 指定路径 / 上传都必须真实存在且是同一套证书与私钥，避免 nginx 上线时才报错
        for field, label in (("pem", "证书"), ("key", "私钥")):
            value = str(data.get(field) or "")
            if not value:
                raise CertError(f"请填写{label}（{field}）路径")
            if not _local_cert_file(value, settings).is_file():
                raise CertError(f"{label}文件不存在：{value}")
        pem_local = _local_cert_file(str(data["pem"]), settings)
        key_local = _local_cert_file(str(data["key"]), settings)
        _check_cert_and_key(pem_local.read_bytes(), key_local.read_bytes())

        if not data.get("end_time") and data.get("pem"):
            times = _cert_times(str(pem_local))
            if times:
                data["make_time"], data["end_time"] = times

        # nginx 在宿主机运行：证书路径入库前转为宿主机可见路径，界面与生成配置保持一致
        data["pem"] = _cert_host_path(str(data["pem"]), settings)
        data["key"] = _cert_host_path(str(data["key"]), settings)

    cert_id = dbops.insert_or_update(conn, T.cert, data)

    row = Repo(conn).by_id(T.cert, cert_id)
    return row_to_json("cert", row) if row is not None else {}


def delete(conn: Connection, settings: Settings, id_: str) -> None:
    for single in str(id_).split(","):
        if not single:
            continue
        row = Repo(conn).by_id(T.cert, single)
        if row is not None:
            _guard_cert_in_use(conn, row, settings)
            if int(str(row.get("type") or 0)) == 1:
                for field in ("pem", "key"):
                    path = str(row.get(field) or "")
                    if path and _in_cert_dir(path, settings):
                        _host_local(path, settings).unlink(missing_ok=True)
            else:
                domain = str(row.get("domain") or "").split(",")[0]
                folder = settings.acme_dir / domain
                if str(row.get("encryption")) == "ECC":
                    folder = settings.acme_dir / (domain + "_ecc")
                if folder.is_dir():
                    shutil.rmtree(folder, ignore_errors=True)

        dbops.delete_where(conn, T.cert, T.cert.c.id == single)
        dbops.delete_where(conn, T.cert_code, T.cert_code.c.cert_id == single)


def _guard_cert_in_use(conn: Connection, row: dict, settings: Settings | None = None) -> None:
    """证书被反向代理引用时拒绝删除，避免 nginx 配置指向不存在的文件。"""
    paths = {_compare_cert_path(row.get(field), settings) for field in ("pem", "key")}
    paths.discard("")
    if not paths:
        return
    names: list[str] = []
    for server in Repo(conn).all(T.server):
        used = {_compare_cert_path(server.get(field), settings) for field in ("pem", "key")}
        if used & paths:
            names.append(str(server.get("server_name") or server.get("listen") or server.get("id")))
    if names:
        raise CertError(f"证书正被反向代理使用（{'、'.join(names[:3])}），请先更换后再删除")


# ---------------------------------------------------------------- 下载
def download_zip(conn: Connection, id_: str, settings: Settings | None = None) -> bytes | None:
    row = Repo(conn).by_id(T.cert, id_)
    if row is None or not row.get("pem") or not row.get("key"):
        return None

    import io

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for field in ("pem", "key"):
            path = _host_local(str(row[field]), settings)
            if path.is_file():
                zip_file.write(path, arcname=path.name)
    return buffer.getvalue()


# ---------------------------------------------------------------- acme-dns
def _build_challenge_domain(domain: str) -> str:
    domain = domain.replace("*", "")
    if domain.startswith("."):
        domain = domain[1:]
    return "_acme-challenge." + domain


def get_txt_value(conn: Connection, settings: Settings, id_: str) -> list[dict]:
    row = Repo(conn).by_id(T.cert, id_)
    if row is None:
        raise CertError(MSG_NO_RECORD)

    if not settings_service.get(conn, "fulldomain"):
        try:
            response = httpx.post(ACME_DNS_AUTH + "/register", data={}, timeout=15)
            payload = response.json()
            for key in ("username", "password", "fulldomain", "subdomain"):
                settings_service.set_value(conn, key, str(payload.get(key) or ""))
        except Exception as exc:  # noqa: BLE001
            raise CertError(MSG_GET_RECORD_FAIL) from exc

    return [
        {
            "domain": _build_challenge_domain(str(row.get("domain") or "")),
            "type": "CNAME",
            "value": settings_service.get(conn, "fulldomain"),
        }
    ]


# ---------------------------------------------------------------- 签发
def _env_for(cert: dict) -> dict[str, str]:
    env = {"HOME": str(Path(cert.get("_home") or ""))}
    dns_type = str(cert.get("dns_type") or "")

    mapping = {
        "ali": [("Ali_Key", "ali_key"), ("Ali_Secret", "ali_secret")],
        "dp": [("DP_Id", "dp_id"), ("DP_Key", "dp_key")],
        "tencent": [("Tencent_SecretId", "tencent_secret_id"), ("Tencent_SecretKey", "tencent_secret_key")],
        "aws": [("AWS_ACCESS_KEY_ID", "aws_access_key_id"), ("AWS_SECRET_ACCESS_KEY", "aws_secret_access_key")],
        "ipv64": [("IPv64_Token", "ipv64_token")],
        "cf": [("CF_Email", "cf_email"), ("CF_Key", "cf_key")],
        "cfToken": [("CF_Token", "cf_token"), ("CF_Account_ID", "cf_account_id"), ("CF_Zone_ID", "cf_zone_id")],
        "gd": [("GD_Key", "gd_key"), ("GD_Secret", "gd_secret")],
        "hw": [
            ("HUAWEICLOUD_Username", "hw_username"),
            ("HUAWEICLOUD_Password", "hw_password"),
            ("HUAWEICLOUD_DomainName", "hw_domain_name"),
        ],
    }

    for env_key, field in mapping.get(dns_type, []):
        value = cert.get(field)
        if value:
            env[env_key] = str(value)
    return env


def _run_acme(args: list[str], env: dict[str, str], timeout: int = 180) -> tuple[int, str]:
    import subprocess

    full_env = {**os.environ, **env}
    try:
        completed = subprocess.run(args, capture_output=True, timeout=timeout, env=full_env, check=False)
    except FileNotFoundError as exc:
        return 127, str(exc)
    except subprocess.TimeoutExpired:
        return 124, "命令执行超时退出"

    raw = (completed.stdout or b"") + (completed.stderr or b"")
    for encoding in ("utf-8", "gbk"):
        try:
            return completed.returncode, raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return completed.returncode, raw.decode("utf-8", errors="replace")


def _validate_domains(domain_text: str) -> list[str]:
    domains = [item.strip() for item in re.split(r"[,\s]+", domain_text) if item.strip()]
    if not domains:
        raise CertError(MSG_DOMAIN_EMPTY)
    for domain in domains:
        if not _DOMAIN_RE.match(domain) or ".." in domain:
            raise CertError(f"域名格式不正确：{domain}")
    return domains


def _parse_cert_path(output: str, marker: str) -> str | None:
    for line in output.splitlines():
        if marker in line:
            value = line.split(marker, 1)[1].strip().replace("\\", "/").replace("//", "/")
            return value
    return None


def apply(conn: Connection, settings: Settings, id_: str, type_: str) -> tuple[bool, str]:
    global _applying

    if platform.system() != "Linux":
        return False, MSG_LINUX_ONLY

    row = Repo(conn).by_id(T.cert, id_)
    if row is None:
        return False, "证书不存在"

    cert_type = int(str(row.get("type") or 0))
    if cert_type == 1:
        return False, "上传或指定本地路径的证书无需签发"
    if cert_type not in (0, 2):
        return False, f"未知证书类型：{cert_type}"

    with _apply_lock:
        if _applying:
            return False, MSG_BUSY
        _applying = True

    try:
        acme_sh = settings.acme_dir / "acme.sh"
        if not acme_sh.is_file():
            ensure_acme(settings)

        domains = _validate_domains(str(row.get("domain") or ""))
        ecc = str(row.get("encryption") or "RSA") == "ECC"
        dns_type = str(row.get("dns_type") or "")

        base = ["sh", str(acme_sh)]
        if type_ == "renew":
            args = base + ["--renew", "--force"]
            if ecc:
                args.append("--ecc")
            args += ["-d", domains[0]]
        else:
            if cert_type == 0 and dns_type not in DNS_NAME:
                return False, MSG_NO_DNS
            if cert_type == 2:
                dns_name = "dns_acmedns"
            else:
                dns_name = DNS_NAME[dns_type]

            args = base + ["--issue", "--dns", dns_name]
            for domain in domains:
                args += ["-d", domain]
            args += ["--keylength", "ec-256" if ecc else "2048", "--server", ACME_SERVER]

        env = _env_for({**row, "_home": str(settings.home)})
        if cert_type == 2:
            env.update(
                {
                    "ACMEDNS_BASE_URL": ACME_DNS_AUTH,
                    "ACMEDNS_USERNAME": settings_service.get(conn, "username") or "",
                    "ACMEDNS_PASSWORD": settings_service.get(conn, "password") or "",
                    "ACMEDNS_SUBDOMAIN": settings_service.get(conn, "subdomain") or "",
                }
            )

        code, output = _run_acme(args, env)
        if "Your cert is in" not in output:
            return False, output or f"acme.sh 退出码 {code}"

        pem = _parse_cert_path(output, "And the full-chain cert is in:")
        key = _parse_cert_path(output, "Your cert key is in:")
        if not pem or not key:
            return False, output or "acme.sh 输出中未找到证书路径"
        update = {
            "pem": _cert_host_path(pem, settings),
            "key": _cert_host_path(key, settings),
            "make_time": dbops.now_ms(),
        }
        times = _cert_times(pem)
        if times:
            update["end_time"] = times[1]
        dbops.update_row(
            conn,
            T.cert,
            id_,
            update,
        )

        if type_ == "renew":
            from . import conf as conf_service

            conf_service.reload_nginx(
                settings,
                settings_service.get(conn, "nginxExe"),
                settings_service.get(conn, "nginxPath"),
                settings_service.get(conn, "nginxDir"),
            )

        return True, output
    except CertError as exc:
        return False, str(exc)
    finally:
        with _apply_lock:
            _applying = False


# ---------------------------------------------------------------- 自动续签
def _effective_end(row: dict) -> int:
    end = int(str(row.get("end_time") or 0) or 0)
    if end:
        return end
    make = int(str(row.get("make_time") or 0) or 0)
    return make + 90 * 24 * 60 * 60 * 1000 if make else 0


def auto_renew_tick(
    conn: Connection, settings: Settings, threshold_days: int = AUTO_RENEW_THRESHOLD_DAYS
) -> list[tuple[str, bool, str]]:
    """巡检开启自动续签且临近到期的证书，逐个续签；返回 (域名, 是否成功, 信息)。"""
    if platform.system() != "Linux":
        return []
    now = dbops.now_ms()
    results: list[tuple[str, bool, str]] = []
    for row in Repo(conn).all(T.cert):
        if str(row.get("auto_renew") or "0").strip().lower() not in {"1", "true", "yes", "on"}:
            continue
        if int(str(row.get("type") or 0)) not in (0, 2):
            continue
        end = _effective_end(row)
        if not end or end - now > threshold_days * 24 * 60 * 60 * 1000:
            continue
        ok, message = apply(conn, settings, str(row["id"]), "renew")
        results.append((str(row.get("domain") or ""), ok, message))
    return results
