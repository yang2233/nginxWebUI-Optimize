"""与 Java 版完全一致的 26 张表，外加 Python 版新增的 ``forward``（正向代理）与 ``operation_log``（操作记录）。

Java 版的自研 ORM 把每个模型映射成一张表：
- 表名 = 类名的 snake_case（``UpstreamServer`` -> ``upstream_server``）
- 列名 = 字段名的 snake_case，除主键 ``id VARCHAR(32)`` 外**全部是 TEXT**
- 每张表都有 ``create_time`` / ``update_time``

MySQL 下为了容纳超过 64KB 的快照/原始配置，少数大字段使用 ``LONGTEXT``；
SQLite 仍保持 ``TEXT``，因此旧库不需要迁移。

这里逐列照抄，目的是让 Python 版可以直接打开 Java 版生成的 ``sqlite.db``，
不需要数据迁移。``forward`` / ``operation_log`` 是纯新增表，不影响读取旧库。
"""

from __future__ import annotations

from sqlalchemy import Column, MetaData, String, Table, Text
from sqlalchemy.dialects.mysql import LONGTEXT

metadata = MetaData()

_ID = String(32)

#: MySQL 建表参数；SQLite 会忽略这些方言参数。
#: InnoDB 提供事务和行锁；utf8mb4 保证中文、emoji 和 nginx 配置里的特殊字符可写入。
_MYSQL_TABLE_OPTIONS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_general_ci",
}

#: 可能超过 MySQL TEXT（64KB）上限的列，MySQL 下改用 LONGTEXT。
#: 快照、回滚前后的配置、map/geo 等原始配置块都可能达到数 MB。
_LONG_TEXT_COLUMNS = {
    ("bak", "content"),
    ("bak", "data"),
    ("bak_sub", "content"),
    ("db_bak", "data"),
    ("db_bak", "counts"),
    ("operate_log", "before_conf"),
    ("operate_log", "after_conf"),
    ("basic", "value"),
    ("http", "value"),
    ("stream", "value"),
    ("param", "value"),
    ("location", "location_param_json"),
    ("server", "pem_str"),
    ("server", "key_str"),
}


def _column_type(table: str, name: str):  # noqa: ANN202
    if (table, name) in _LONG_TEXT_COLUMNS:
        return Text().with_variant(LONGTEXT, "mysql")
    return Text()


def _t(name: str, columns: list[str]) -> Table:
    return Table(
        name,
        metadata,
        Column("id", _ID, primary_key=True),
        *(Column(c, _column_type(name, c)) for c in columns),
        Column("create_time", Text),
        Column("update_time", Text),
        **_MYSQL_TABLE_OPTIONS,
    )


admin = _t(
    "admin",
    ["name", "pass", "key", "auth", "api", "token", "token_timeout", "auto_key", "type", "descr"],
)
admin_group = _t("admin_group", ["admin_id", "group_id"])
bak = _t("bak", ["time", "descr", "content", "data"])
bak_sub = _t("bak_sub", ["bak_id", "name", "content"])
db_bak = _t("db_bak", ["time", "descr", "data", "counts"])
basic = _t("basic", ["name", "value", "seq", "enable"])
forward = _t(
    "forward",
    [
        "name", "listen", "resolver", "descr", "enable",
        "deny_allow", "deny_id", "allow_id", "password_id", "forward_param_json", "location_json", "server_param_json", "seq",
        "listen_json",
        "resolver_valid", "resolver_ipv6_off", "resolver_timeout", "reuseport",
        "connect_enable", "connect_allow", "connect_timeout", "data_timeout",
        "ssl_server_name", "http_version", "next_upstream", "next_tries", "next_timeout",
        "access_log", "error_log",
    ],
)
cert = _t(
    "cert",
    [
        "domain", "descr", "source", "pem", "key", "type", "encryption", "make_time", "end_time",
        "auto_renew", "dns_type", "dp_id", "dp_key", "tencent_secret_id",
        "tencent_secret_key", "ali_key", "ali_secret", "cf_email", "cf_key",
        "cf_token", "cf_account_id", "cf_zone_id", "gd_key", "gd_secret",
        "hw_username", "hw_password", "hw_domain_name", "aws_access_key_id",
        "aws_secret_access_key", "ipv64_token",
    ],
)
cert_code = _t("cert_code", ["cert_id", "domain", "type", "value"])
credit = _t("credit", ["key", "admin_id"])
deny_allow = _t("deny_allow", ["name", "ip", "descr"])
group = _t("group", ["parent_id", "name"])
http = _t("http", ["name", "value", "unit", "seq", "enable"])
location = _t(
    "location",
    [
        "server_id", "path", "type", "location_param_json", "return_url",
        "return_path", "value", "upstream_type", "upstream_id", "upstream_path",
        "root_path", "root_page", "root_type", "header", "header_host",
        "websocket", "cros", "descr", "enable",
    ],
)
log = _t("log", ["path"])
operate_log = _t("operate_log", ["admin_name", "before_conf", "after_conf"])
param = _t(
    "param",
    [
        "server_id", "location_id", "upstream_id", "template_id", "name", "value",
        "template_value", "template_name", "position",
    ],
)
password = _t("password", ["name", "pass", "path", "descr", "path_str"])
remote = _t(
    "remote",
    [
        "protocol", "ip", "port", "status", "credit_key", "name", "pass",
        "version", "system", "descr", "monitor", "parent_id", "type", "nginx",
        "select",
    ],
)
server = _t(
    "server",
    [
        "server_name", "listen", "def", "ipv6", "rewrite", "rewrite_listen",
        "http_share", "ssl", "http2", "proxy_protocol", "pem", "key", "ssl_ciphers", "proxy_type",
        "listen_json",
        "proxy_upstream_id", "pem_str", "key_str", "enable", "descr",
        "protocols", "password_id", "seq", "deny_allow", "deny_id", "allow_id", "reuseport",
        "access_log", "error_log",
    ],
)
setting = _t("setting", ["key", "value"])
stream = _t("stream", ["name", "value", "seq", "enable"])
template = _t("template", ["name", "def"])
upstream = _t("upstream", ["name", "tactics", "proxy_type", "monitor", "descr", "seq", "enable"])
upstream_server = _t(
    "upstream_server",
    [
        "upstream_id", "server", "port", "weight", "fail_timeout", "max_fails",
        "max_conns", "status", "param", "monitor_status", "enable",
    ],
)
www = _t("www", ["dir", "descr"])
operation_log = _t(
    "operation_log",
    [
        "time", "admin_id", "admin_name", "ip", "method", "path",
        "module", "action", "result", "status", "duration_ms", "message",
    ],
)

ALL_TABLES: dict[str, Table] = {t.name: t for t in metadata.tables.values()}

# --- 与 Java @InitValue 对齐的默认值（INSERT 时字段为 None 就补上）--------------
DEFAULTS: dict[str, dict[str, str]] = {
    "server": {
        "def": "0",
        "ipv6": "0",
        "rewrite": "0",
        "rewrite_listen": "",
        "http_share": "0",
        "ssl": "0",
        "http2": "0",
        "proxy_protocol": "0",
        "proxy_type": "0",
        "reuseport": "false",
        "enable": "true",
        "protocols": "TLSv1.2 TLSv1.3",
        "deny_allow": "0",
    },
    "location": {
        "type": "0",
        "return_path": "1",
        "upstream_type": "http",
        "header": "1",
        "header_host": "$host",
        "websocket": "0",
        "cros": "0",
        "enable": "1",
    },
    "forward": {
        "resolver": "223.5.5.5 8.8.8.8",
        "enable": "true",
        "deny_allow": "0",
        "resolver_valid": "30",
        "resolver_ipv6_off": "true",
        "resolver_timeout": "5",
        "reuseport": "true",
        "connect_enable": "false",
        "connect_allow": "443 80",
        "connect_timeout": "30",
        "data_timeout": "120",
        "ssl_server_name": "true",
        "http_version": "1.1",
        "next_upstream": "error timeout http_502 http_503",
        "next_tries": "2",
        "next_timeout": "10",
    },
    "upstream_server": {"enable": "1"},
    "http": {"seq": "0", "enable": "true"},
    "basic": {"enable": "true"},
    "stream": {"enable": "true"},
    "upstream": {"proxy_type": "0", "monitor": "0", "enable": "true"},
    "template": {"def": ""},
    "cert": {"type": "0", "encryption": "RSA", "auto_renew": "0"},
}
