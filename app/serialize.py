"""模型序列化：snake_case 行 -> 前端要的 camelCase JSON。

Java 版用 snack3 输出，规则是：
- 所有列转 camelCase
- 值为 null 的字段**不输出**
- 数值列（Integer / Long）输出数字，布尔列输出 true/false
"""

from __future__ import annotations

from typing import Any, Mapping

from .jsonutil import camel


def _bool(value: Any) -> bool:
    return str(value).strip().lower() in {"true", "1"}


INT_FIELDS: dict[str, set[str]] = {
    "basic": {"seq"},
    "http": {"seq"},
    "stream": {"seq"},
    "server": {"def", "ipv6", "rewrite", "http_share", "ssl", "http2", "proxy_protocol", "proxy_type", "seq", "deny_allow"},
    "forward": {
        "deny_allow",
        "seq",
        "resolver_valid",
        "resolver_timeout",
        "connect_timeout",
        "data_timeout",
        "next_tries",
        "next_timeout",
    },
    "location": {"type", "return_path", "header", "websocket", "cros", "enable"},
    "upstream": {"proxy_type", "monitor", "seq"},
    "upstream_server": {
        "port",
        "weight",
        "fail_timeout",
        "max_fails",
        "max_conns",
        "monitor_status",
        "enable",
    },
    "param": {"position"},
    "admin": {"type", "token_timeout"},
    "remote": {"port", "status", "monitor", "type", "nginx"},
    "cert": {"type", "make_time", "end_time", "auto_renew"},
    "operation_log": {"status", "duration_ms"},
}

BOOL_FIELDS: dict[str, set[str]] = {
    "forward": {"enable", "resolver_ipv6_off", "reuseport", "connect_enable", "ssl_server_name"},
    "server": {"enable", "reuseport"},
    "http": {"enable"},
    "admin": {"auth"},
    "remote": {"select"},
}

#: 明确不输出的列（Java 端 @JsonIgnore 且非 null 时也不该出现）
HIDDEN_FIELDS: dict[str, set[str]] = {
    "admin": {"pass", "key", "token", "auto_key", "api"},
    "bak": {"data"},
}


def row_to_json(
    table_name: str,
    row: Mapping[str, Any],
    *,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    ints = INT_FIELDS.get(table_name, set())
    bools = BOOL_FIELDS.get(table_name, set())
    hidden = HIDDEN_FIELDS.get(table_name, set())

    out: dict[str, Any] = {}
    for column, value in row.items():
        if value is None or column in hidden:
            continue

        if column in {"create_time", "update_time"}:
            try:
                value = int(str(value))
            except (TypeError, ValueError):
                pass
        elif column in ints:
            try:
                value = int(str(value).strip())
            except (TypeError, ValueError):
                # 旧数据可能因超大数字被 JSON 序列化成科学计数法；
                # 保留原值让前端能看到并修正，而不是静默消失。
                if table_name == "upstream_server" and column == "max_conns":
                    out[camel(column)] = str(value).strip()
                continue
        elif column in bools:
            value = _bool(value)

        out[camel(column)] = value

    if extra:
        out.update({key: value for key, value in extra.items() if value is not None})
    return out


def rows_to_json(table_name: str, rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [row_to_json(table_name, row) for row in rows]
