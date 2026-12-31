"""监听绑定（方案 A）：结构化 ``listen_json`` 与旧单 IP / 单协议列之间的互转。

``listen_json`` 为 JSON 数组 ``[{"ip": str, "port": str, "ssl": 0|1}, ...]``，
顺序即显示顺序。旧库没有该列时从 ``listen / ssl / rewrite_listen / http_share``
推导；保存时再回写旧列摘要，保证文件命名、日志端口、端口检测等旧消费方仍可用。
"""

from __future__ import annotations

import json
import re
from typing import Any

_PORT_RE = re.compile(r"^\d+(?:-\d+)?$")


def _truthy(value: Any) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def parse_bindings(raw: Any) -> list[dict]:
    """``listen_json`` -> ``[{ip, port, ssl}]``；空 / 非法返回 ``[]``。"""
    if isinstance(raw, list):
        items = raw
    else:
        text = str(raw or "").strip()
        if not text:
            return []
        try:
            items = json.loads(text)
        except ValueError:
            return []
    if not isinstance(items, list):
        return []
    out: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        port = str(item.get("port") or "").strip()
        if not port:
            continue
        entry = {
            "ip": str(item.get("ip") or "").strip(),
            "port": port,
            "ssl": 1 if _truthy(item.get("ssl")) else 0,
        }
        if "udp" in item:
            entry["udp"] = 1 if _truthy(item.get("udp")) else 0
        out.append(entry)
    return out


def split_legacy(listen: Any) -> tuple[str, list[str]]:
    """旧 ``listen`` 串 -> ``(host, ports)``；兼容 IPv6 方括号与多端口。"""
    text = str(listen or "").strip()
    if not text:
        return "", []
    if text.startswith("["):
        end = text.find("]")
        if end > 0:
            host, ports = text[: end + 1], text[end + 1:].lstrip(":")
        else:
            host, ports = "", text
    elif ":" in text:
        index = text.rfind(":")
        host, ports = text[:index], text[index + 1:]
    else:
        host, ports = "", text
    return host, [part.strip() for part in ports.split(",") if part.strip()]


def _join(host: str, ports: list[str]) -> str:
    body = ",".join(ports)
    return (host + ":" if host else "") + body


def bindings_from_legacy(row: dict, kind: str) -> list[dict]:
    """旧列推导绑定。``kind``: ``http`` / ``stream`` / ``forward``。"""
    host, ports = split_legacy(row.get("listen"))
    ssl_on = _truthy(row.get("ssl"))
    if kind == "stream":
        udp = str(row.get("proxy_type") or "").strip() == "2"
        return [
            {"ip": host, "port": port, "ssl": 1 if ssl_on else 0, "udp": 1 if udp else 0}
            for port in ports
        ]
    if kind == "forward":
        return [{"ip": host, "port": port, "ssl": 0} for port in ports]
    bindings = [{"ip": host, "port": port, "ssl": 1 if ssl_on else 0} for port in ports]
    if kind == "http" and _truthy(row.get("http_share")):
        rhost, rports = split_legacy(row.get("rewrite_listen"))
        bindings += [{"ip": rhost, "port": port, "ssl": 0} for port in rports]
    return bindings


def bindings_of(row: dict, kind: str) -> list[dict]:
    """优先结构化列，回退旧列推导。"""
    bindings = parse_bindings(row.get("listen_json"))
    if bindings:
        return bindings
    return bindings_from_legacy(row, kind)


def listen_json_of(row: dict, kind: str) -> str:
    """读取时统一返回规范化 bindings JSON（旧数据自动推导）。"""
    return json.dumps(bindings_of(row, kind), ensure_ascii=False, separators=(",", ":"))


def legacy_from_bindings(bindings: list[dict], kind: str, rewrite: bool, share: bool) -> dict:
    """由绑定回写旧列摘要（listen / ssl / rewrite_listen / http_share / rewrite）。"""
    https = [b for b in bindings if b["ssl"]]
    plain = [b for b in bindings if not b["ssl"]]
    out: dict = {"ssl": "1" if https else "0"}
    if kind == "http":
        if https:
            main, rplain = https, plain
            out["rewrite_listen"] = _join(rplain[0]["ip"] if rplain else "", [b["port"] for b in rplain])
            out["http_share"] = "1" if share else "0"
            out["rewrite"] = "1" if rewrite else "0"
        else:
            main = bindings
            out["rewrite_listen"] = ""
            out["http_share"] = "0"
            out["rewrite"] = "0"
    else:
        main = bindings
        if kind == "stream":
            out["proxy_type"] = "2" if any(b.get("udp") for b in bindings) else "1"
    out["listen"] = _join(main[0]["ip"] if main else "", [b["port"] for b in main])
    return out


def _port_ok(port: str) -> bool:
    if not _PORT_RE.match(port):
        return False
    bounds = [int(part) for part in port.split("-")]
    return all(1 <= value <= 65535 for value in bounds) and (len(bounds) == 1 or bounds[0] <= bounds[1])


def check_bindings(bindings: list[dict], kind: str, rewrite: bool, share: bool) -> None:
    """绑定级校验；不合法抛 ``ValueError``（中文提示）。"""
    if not bindings:
        raise ValueError("请至少添加一条监听")
    seen: set[tuple[str, str]] = set()
    for binding in bindings:
        port = binding["port"]
        if not _port_ok(port):
            raise ValueError(f"端口不正确：{port}")
        key = (binding["ip"], port)
        if key in seen:
            raise ValueError(f"监听重复：{binding['ip'] or '*'}:{port}")
        seen.add(key)
    if kind != "http":
        return
    https_ports = {b["port"] for b in bindings if b["ssl"]}
    plain_ports = {b["port"] for b in bindings if not b["ssl"]}
    if https_ports and plain_ports:
        if not rewrite and not share:
            raise ValueError("请选择 HTTP 监听的用途：共用 server 或强制跳转 HTTPS")
        if https_ports & plain_ports:
            raise ValueError("HTTP 端口不能与 HTTPS 监听端口相同")
    if (rewrite or share) and not plain_ports:
        raise ValueError("开启共用 server / 强制跳转后请添加 HTTP 监听")
