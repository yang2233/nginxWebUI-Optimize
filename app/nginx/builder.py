"""配置生成内核：逐行移植 Java 版 ``ConfService.buildConf``。

这个文件是 Python 重写的地基——金样本 ``conf-basic.conf`` 用于锁定生成顺序与
缩进；默认代理头、``proxy_redirect`` 已按产品要求移除，金样本同步更新。
移植时保留 Java 版的顺序与边界行为（包括 ``StrUtil.isNotEmpty`` 不做 trim、
``String.split`` 丢弃尾部空串等），否则输出会有细微差异。

与 Java 版的有意差异（不影响输出）：
- 参数名 trim 后拼空格改为局部变量，不再改写入参对象；
- ``Integer.parseInt`` 遇到空值不再抛异常，而是按 0 处理。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .. import capabilities
from .. import tables as T
from ..listen import bindings_of
from ..repo import Repo, Row
from .ast import NgxBlock, NgxConfig, NgxDumper, NgxParam, NgxRaw
from .utils import handle_conf, handle_path

_FILE_UNSAFE = re.compile(r"[!@#$%^&*()_+=\{\}\[\]\"<>,/;':\\|`~]+")
RAW_PARAM = "__raw__"

DEFAULT_SSL_CIPHERS = (
    "ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:"
    "ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:"
    "ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305:"
    "DHE-RSA-AES128-GCM-SHA256:DHE-RSA-AES256-GCM-SHA384:"
    "!aNULL:!eNULL:!DH:!EXPORT:!DES:!RC4:!MD5:!PSK:!RC"
)
SSL_DEFAULT_PARAMS = {"ssl_session_timeout", "ssl_ciphers", "ssl_prefer_server_ciphers"}

#: 正向代理默认 DNS（用户可在页面上改成内网 DNS）
FORWARD_DEFAULT_RESOLVER = "223.5.5.5 8.8.8.8"
#: 正向代理默认访问/错误日志（文件名会再按监听端口加前缀，多个代理互不混淆）
FORWARD_DEFAULT_ACCESS_LOG = "logs/proxy_access.log combined buffer=32k flush=5s"
FORWARD_DEFAULT_ERROR_LOG = "logs/proxy_error.log warn"
#: TCP/UDP（stream）代理独立日志格式；不写全局 access_log，仅定义格式供每个 server 使用
STREAM_LOG_FORMAT_NAME = "nginxwebui_stream"
STREAM_LOG_FORMAT_VALUE = (
    "'$remote_addr [$time_local] ' "
    "'$protocol $status $bytes_sent $bytes_received ' "
    "'$session_time \"$upstream_addr\" ' "
    "'\"$upstream_bytes_sent\" \"$upstream_bytes_received\" \"$upstream_connect_time\"'"
)
#: TCP/UDP 默认访问/错误日志（按协议区分文件名，再按监听端口加前缀）
STREAM_DEFAULT_ACCESS_LOG = "logs/{protocol}_access.log nginxwebui_stream buffer=32k flush=5s"
STREAM_DEFAULT_ERROR_LOG = "logs/{protocol}_error.log warn"
#: 正向代理参数里用于标记“默认参数已展开、按参数表为准”的隐藏行
FORWARD_PARAMS_EXPANDED = "__params_expanded__"


# --------------------------------------------------------------------------- 工具
def _s(value) -> str:
    """Java ``String.valueOf`` 风格：None -> ``""``。"""
    return "" if value is None else str(value)


def _java_s(value) -> str:
    """Java 字符串拼接里的 null 会变成 ``"null"``。"""
    return "null" if value is None else str(value)


def _empty(value) -> bool:
    """对应 ``StrUtil.isEmpty``：null 或空串（空白不算空）。"""
    return value is None or value == ""


def _not_empty(value) -> bool:
    return not _empty(value)


def _int(value, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _bool(value) -> bool:
    """对应 Boolean 字段的解析：``true``/``1`` 为真。"""
    return str(value).strip().lower() in {"true", "1"}


def _log_with_port(value: str, port: str) -> str:
    """给代理日志文件名加监听端口前缀，避免多个代理写同一个文件。"""
    text = value.strip()
    if not text or not port:
        return text

    path, _, options = text.partition(" ")
    if path in {"off", "stderr", "stdout"} or path.startswith("syslog:"):
        return text

    normalized = path.replace("\\", "/")
    parent, _, name = normalized.rpartition("/")
    name = re.sub(r"^\d+_", "", name)
    name = f"{port}_{name}"
    path = f"{parent}/{name}" if parent else name
    return path + (f" {options}" if options else "")


def _enabled(value) -> bool:
    """旧数据没有 enable 列时按启用处理。"""
    return value is None or str(value).strip().lower() not in {"false", "0", "no", "off"}


def _java_split(text: str, sep: str = "\n") -> list[str]:
    """``String.split`` 会丢掉尾部空串。"""
    parts = text.split(sep)
    while parts and parts[-1] == "":
        parts.pop()
    return parts


@dataclass
class ConfFile:
    name: str
    conf: str


@dataclass
class ConfExt:
    conf: str = ""
    file_list: list[ConfFile] = field(default_factory=list)


# --------------------------------------------------------------------------- 主体
class ConfBuilder:
    def __init__(self, repo: Repo):
        self.repo = repo
        self._dumper = NgxDumper()

    # ------------------------------------------------------------ 入口
    def build_conf(self, decompose: bool = False) -> ConfExt:
        self.repo.prefetch()
        conf_ext = ConfExt()
        config = NgxConfig()

        # 基础参数：worker_processes / events {...} 等，按 seq 升序
        for basic in self.repo.basic_list():
            if not _enabled(basic.get("enable")):
                continue
            config.add_entry(NgxParam(_s(basic["name"]).strip() + " " + _s(basic["value"]).strip()))

        # http 块
        http_block = NgxBlock("http")
        has_http = False

        for item in self.repo.http_list():
            if not _enabled(item.get("enable")):
                continue
            if _s(item["name"]) == RAW_PARAM:
                text = _s(item["value"])
                if text.strip():
                    http_block.add_entry(NgxRaw(text))
            else:
                http_block.add_entry(NgxParam(_s(item["name"]).strip() + " " + _s(item["value"]).strip()))
            has_http = True

        if self._build_deny_allow(http_block, "http", conf_ext):
            has_http = True

        for upstream in self.repo.upstreams_by_proxy_type(0):
            if not _enabled(upstream.get("enable")):
                continue
            block = self._build_http_upstream(upstream)
            has_http = True
            if decompose:
                filename = self._add_conf_file_block(conf_ext, f"upstreams.{_s(upstream['name'])}.conf", block)
                http_block.add_entry(NgxParam("include " + filename))
            else:
                http_block.add_entry(block)

        for server in self.repo.servers_by_proxy_types(["0"]):
            if not _bool(server["enable"]):
                continue
            block = self.build_server_block(server, conf_ext)
            redirect = (
                self.build_redirect_block(server)
                if self._should_redirect(server) and not self._should_share_http(server)
                else None
            )
            has_http = True
            if decompose:
                name = _s(server["server_name"]) if _not_empty(server["server_name"]) else "all"
                filename = self._add_conf_file_block(conf_ext, name + ".conf", block)
                if redirect is not None:
                    self._add_conf_file_block(conf_ext, name + ".conf", redirect)
                include = NgxParam("include " + filename)
                if self._no_contain(http_block, include):
                    http_block.add_entry(include)
            else:
                http_block.add_entry(block)
                if redirect is not None:
                    http_block.add_entry(redirect)

        # 正向代理：仍然是 http 块里的 server，只是转发目标是客户端请求里的域名
        for forward in self.repo.forwards():
            if not _enabled(forward.get("enable")):
                continue
            block = self.build_forward_block(forward, conf_ext)
            has_http = True
            if decompose:
                # 名称只是页面标签，不进入配置；文件名用「转发标识 + 监听地址」
                filename = self._add_conf_file_block(
                    conf_ext, self.forward_file_name(forward["listen"]), block
                )
                include = NgxParam("include " + filename)
                if self._no_contain(http_block, include):
                    http_block.add_entry(include)
            else:
                http_block.add_entry(block)

        if has_http:
            config.add_entry(http_block)

        # stream 块
        stream_block = NgxBlock("stream")
        has_stream = False

        has_stream_log_format = False
        for item in self.repo.stream_list():
            if not _enabled(item.get("enable")):
                continue
            item_name = _s(item["name"]).strip()
            item_value = _s(item["value"])
            first_token = item_value.strip().split(None, 1)[0] if item_value.strip() else ""
            if item_name == "log_format" and first_token == STREAM_LOG_FORMAT_NAME:
                has_stream_log_format = True
            if item_name == RAW_PARAM:
                text = item_value
                if re.search(
                    rf"(?m)^\s*log_format\s+{re.escape(STREAM_LOG_FORMAT_NAME)}\b", text
                ):
                    has_stream_log_format = True
                if text.strip():
                    stream_block.add_entry(NgxRaw(text))
            else:
                stream_block.add_entry(NgxParam(item_name + " " + item_value))
            has_stream = True

        if self._build_deny_allow(stream_block, "stream", conf_ext):
            has_stream = True

        stream_servers = [
            server
            for server in self.repo.servers_by_proxy_types(["1", "2"])
            if _bool(server["enable"])
        ]
        if stream_servers:
            if not has_stream_log_format:
                stream_block.add_entry(
                    NgxParam("log_format " + STREAM_LOG_FORMAT_NAME + " " + STREAM_LOG_FORMAT_VALUE)
                )
            has_stream = True

        for upstream in self.repo.upstreams_by_proxy_type(1):
            if not _enabled(upstream.get("enable")):
                continue
            block = self.build_upstream_block(upstream)
            if decompose:
                filename = self._add_conf_file_block(conf_ext, f"upstreams.{_s(upstream['name'])}.conf", block)
                stream_block.add_entry(NgxParam("include " + filename))
            else:
                stream_block.add_entry(block)
            has_stream = True

        for server in stream_servers:
            block = self.build_server_block(server, conf_ext)
            if decompose:
                proxy_type = _int(server["proxy_type"])
                type_name = {0: "http", 1: "tcp", 2: "udp"}.get(proxy_type, "")
                filename = self._add_conf_file_block(conf_ext, f"{type_name}.{_s(server['listen'])}.conf", block)
                stream_block.add_entry(NgxParam("include " + filename))
            else:
                stream_block.add_entry(block)
            has_stream = True

        if has_stream:
            config.add_entry(stream_block)

        conf = handle_conf(self._dumper.dump(config)) or ""
        # 把多个连续分号压成一个
        while ";;" in conf:
            conf = conf.replace(";;", ";")

        conf_ext.conf = conf
        conf_ext.file_list.sort(key=lambda item: item.name)
        return conf_ext

    def build_global_preview(self, kind: str) -> str:
        """生成基础 / HTTP / Stream 参数的配置片段，只包含当前页全局参数。

        与 build_conf 中对应片段保持同一顺序和输出规则；不包含站点、代理、
        upstream 与自动生成项（如四层自动 log_format）。
        """
        if kind not in {"basic", "http", "stream"}:
            raise ValueError("不支持的参数类型")
        self.repo.prefetch()
        config = NgxConfig()
        if kind == "basic":
            for basic in self.repo.basic_list():
                if not _enabled(basic.get("enable")):
                    continue
                config.add_entry(
                    NgxParam(_s(basic["name"]).strip() + " " + _s(basic["value"]).strip())
                )
        else:
            block = NgxBlock(kind)
            rows = self.repo.http_list() if kind == "http" else self.repo.stream_list()
            has_params = False
            for item in rows:
                if not _enabled(item.get("enable")):
                    continue
                name = _s(item["name"]).strip()
                value = _s(item["value"])
                if name == RAW_PARAM:
                    if not value.strip():
                        continue
                    block.add_entry(NgxRaw(value))
                else:
                    block.add_entry(NgxParam(name + " " + value))
                has_params = True
            if not has_params:
                return ""
            config.add_entry(block)
        return (handle_conf(self._dumper.dump(config)) or "").strip()

    # ------------------------------------------------------------ preview
    def build_preview(
        self,
        server: Row,
        locations: list[Row],
        params: list[Row],
        *,
        location_params: dict[str, list[Row]] | None = None,
        decompose: bool = False,
    ) -> dict:
        """生成"未保存的反向代理"的配置预览，不写库、不落地。

        返回 ``fileName`` / ``conf`` / ``files`` / ``main``：
        - 非拆分模式：``conf`` 是 nginx.conf 里 http 块中的 server 片段
        - 拆分模式：``conf`` 是 conf.d/<name>.conf 的完整内容，``main`` 是 include 行
        """
        conf_ext = ConfExt()
        block = self.build_server_block(
            server,
            conf_ext,
            locations=locations,
            params=params,
            location_params=location_params,
            deny_server=server,
        )
        redirect = (
            self.build_redirect_block(server)
            if self._should_redirect(server) and not self._should_share_http(server)
            else None
        )

        if decompose:
            if _int(server["proxy_type"]) == 0:
                name = _s(server["server_name"]).strip() or "all"
                filename = name + ".conf"
            else:
                type_name = {1: "tcp", 2: "udp"}.get(_int(server["proxy_type"]), "server")
                filename = f"{type_name}.{_s(server['listen'])}.conf"
            include = self._add_conf_file_block(conf_ext, filename, block)
            if redirect is not None:
                self._add_conf_file_block(conf_ext, name + ".conf", redirect)
            files = [{"name": item.name, "conf": item.conf} for item in conf_ext.file_list]
            primary_name = include.split("/", 1)[1]
            primary = next((item for item in files if item["name"] == primary_name), files[0])
            return {
                "fileName": primary["name"],
                "conf": primary["conf"],
                "files": files,
                "include": include,
                "main": f"include {include};",
                "decompose": True,
            }

        text = self._build_str_block(block)
        if redirect is not None:
            text = text + "\n" + self._build_str_block(redirect)
        return {
            "fileName": "nginx.conf",
            "conf": text,
            "files": [{"name": item.name, "conf": item.conf} for item in conf_ext.file_list],
            "include": None,
            "main": text,
            "decompose": False,
        }

    # ------------------------------------------------------------ server
    def build_server_block(
        self,
        server: Row,
        conf_ext: ConfExt,
        *,
        locations: list[Row] | None = None,
        params: list[Row] | None = None,
        location_params: dict[str, list[Row]] | None = None,
        deny_server: Row | None = None,
    ) -> NgxBlock:
        block = NgxBlock()
        type_name = "server" + ("" if _int(server["proxy_type"]) == 0 else _s(server["proxy_type"]))
        server_params = params if params is not None else self.repo.params_for(_s(server["id"]), type_name)

        if _int(server["proxy_type"]) == 0:
            block.add_value("server")
            self._add_descr(block, server["descr"])

            # 前置参数：放在 server_name / listen 等自动生成指令之前
            for param in server_params:
                if _int(param["position"], 0) == 1:
                    if _int(server["ssl"]) == 1 and _s(param["name"]) in SSL_DEFAULT_PARAMS:
                        continue
                    self._add_param(block, param)

            if _not_empty(server["server_name"]):
                block.add_entry(NgxParam("server_name " + _s(server["server_name"])))

            self._http_listen_port(server, block, False)
            if _int(server["ipv6"]) == 1:
                self._http_listen_port(server, block, True)
            if self._should_share_http(server):
                self._http_plain_listen(server, block, False)
                if _int(server["ipv6"]) == 1:
                    self._http_plain_listen(server, block, True)

            if _int(server["ssl"]) == 1 and _int(server["http2"]) == 2:
                block.add_entry(NgxParam("http2 on"))

            # 密码配置
            self._add_basic_auth(block, server["password_id"])

            self._set_server_ssl(server, block, server_params)
            if self._should_share_http(server) and _int(server["rewrite"]) == 1:
                self._add_redirect_if(server, block)

            # IP 黑白名单
            self._build_deny_allow(
                block,
                "server",
                conf_ext,
                server_override=deny_server if deny_server is not None else server,
            )

            # 自定义参数
            for param in server_params:
                if _int(param["position"], 0) != 0:
                    continue
                if _int(server["ssl"]) == 1 and _s(param["name"]) in SSL_DEFAULT_PARAMS:
                    continue
                self._add_param(block, param)

            # location
            location_rows = locations if locations is not None else self.repo.locations(_s(server["id"]))
            for location in location_rows:
                if _int(location["enable"]) == 1:
                    per_location = (location_params or {}).get(_s(location["id"]))
                    block.add_entry(self._build_location(location, server, params=per_location))
        else:
            block.add_value("server")
            self._add_descr(block, server["descr"])

            # 前置参数：放在 listen / proxy_pass 等自动生成指令之前
            for param in server_params:
                if _int(param["position"], 0) == 1:
                    if _int(server["ssl"]) == 1 and _s(param["name"]) in SSL_DEFAULT_PARAMS:
                        continue
                    self._add_param(block, param)

            self._tcp_listen_port(server, block, False)
            if _int(server["ipv6"]) == 1:
                self._tcp_listen_port(server, block, True)

            upstream = self.repo.by_id(T.upstream, server["proxy_upstream_id"])
            if upstream is not None:
                block.add_entry(NgxParam("proxy_pass " + _s(upstream["name"])))

            self._set_server_ssl(server, block, server_params)
            self._build_deny_allow(
                block,
                "server",
                conf_ext,
                server_override=deny_server if deny_server is not None else server,
            )

            # TCP/UDP 独立日志：优先使用表单里的访问/错误日志，默认按监听端口 + 协议生成；
            # Server 级参数里显式配置 access_log / error_log 时以参数为准，避免重复生成。
            custom_log_names = {_s(param["name"]).strip().lower() for param in server_params}
            protocol = "udp" if _int(server["proxy_type"]) == 2 else "tcp"
            _, log_ports = self._split_listen(_s(server["listen"]))
            log_port = str(log_ports[0]) if log_ports else ""
            if log_port:
                if "access_log" not in custom_log_names:
                    access_text = (
                        _s(server.get("access_log")).strip()
                        or STREAM_DEFAULT_ACCESS_LOG.format(protocol=protocol)
                    )
                    access_log = _log_with_port(access_text, log_port)
                    if access_log:
                        block.add_entry(NgxParam("access_log " + access_log))
                if "error_log" not in custom_log_names:
                    error_text = (
                        _s(server.get("error_log")).strip()
                        or STREAM_DEFAULT_ERROR_LOG.format(protocol=protocol)
                    )
                    error_log = _log_with_port(error_text, log_port)
                    if error_log:
                        block.add_entry(NgxParam("error_log " + error_log))

            for param in server_params:
                if _int(param["position"], 0) != 0:
                    continue
                if _int(server["ssl"]) == 1 and _s(param["name"]) in SSL_DEFAULT_PARAMS:
                    continue
                self._add_param(block, param)

        return block

    def build_forward_block(self, forward: Row, conf_ext: ConfExt) -> NgxBlock:
        """生成一条正向代理的 server 块（HTTP 明文代理）。

        nginx 标准模块不支持 ``CONNECT`` 隧道，HTTPS 站点需要编译
        ``ngx_http_proxy_connect_module``；这里只生成通用可用的 HTTP 代理。
        转发目标来自客户端请求里的 Host / URI，所以 ``proxy_pass`` 必须写成
        带变量的形式，并在 server 内配置 ``resolver``。
        """
        block = NgxBlock("server")
        self._add_descr(block, forward["descr"])
        # server 级自定义参数：前置的写在 listen 之前
        server_params_raw = forward.get("server_param_json")
        self._add_forward_params(block, server_params_raw, 1)
        self._add_forward_listen(
            block,
            forward,
            _enabled(forward.get("reuseport")),
        )

        resolver = _s(forward.get("resolver")).strip() or FORWARD_DEFAULT_RESOLVER
        resolver_parts = [
            part
            for part in resolver.split()
            if not part.startswith(("valid=", "ipv6=", "status_zone="))
        ]
        resolver_valid = max(1, _int(forward.get("resolver_valid"), 30))
        resolver_parts.append(f"valid={resolver_valid}s")
        if _enabled(forward.get("resolver_ipv6_off")):
            resolver_parts.append("ipv6=off")
        block.add_entry(NgxParam("resolver " + " ".join(resolver_parts)))
        block.add_entry(
            NgxParam(f"resolver_timeout {max(1, _int(forward.get('resolver_timeout'), 5))}s")
        )

        if _bool(forward.get("connect_enable")):
            block.add_entry(NgxParam("proxy_connect"))
            block.add_entry(
                NgxParam("proxy_connect_allow " + (_s(forward.get("connect_allow")).strip() or "443 80"))
            )
            block.add_entry(
                NgxParam(
                    f"proxy_connect_connect_timeout {max(1, _int(forward.get('connect_timeout'), 30))}s"
                )
            )
            block.add_entry(
                NgxParam(
                    f"proxy_connect_data_timeout {max(1, _int(forward.get('data_timeout'), 120))}s"
                )
            )

        if _enabled(forward.get("ssl_server_name")):
            block.add_entry(NgxParam("proxy_ssl_server_name on"))

        http_version = _s(forward.get("http_version")).strip() or "1.1"
        block.add_entry(NgxParam("proxy_http_version " + http_version))

        _, listen_ports = self._split_listen(_s(forward["listen"]).strip())
        log_port = str(listen_ports[0]) if listen_ports else ""
        access_log = _log_with_port(
            _s(forward.get("access_log")).strip() or FORWARD_DEFAULT_ACCESS_LOG, log_port
        )
        if access_log:
            block.add_entry(NgxParam("access_log " + access_log))
        error_log = _log_with_port(
            _s(forward.get("error_log")).strip() or FORWARD_DEFAULT_ERROR_LOG, log_port
        )
        if error_log:
            block.add_entry(NgxParam("error_log " + error_log))

        self._add_basic_auth(block, forward.get("password_id"))
        self._build_deny_allow(block, "server", conf_ext, server_override=forward)

        # server 级自定义参数：追加的写在 location 之前
        self._add_forward_params(block, server_params_raw, 0)

        raw_params = forward.get("forward_param_json")
        params = self._forward_param_rows(raw_params)
        # 新版界面会把默认参数展开后一起提交并带上标记，这时完全按参数表生成；
        # 没带标记的是历史数据，继续自动补齐默认指令（同名参数优先）。
        expanded = any(
            str(row.get("name") or "").strip() == FORWARD_PARAMS_EXPANDED for row in params
        )

        locations = self._forward_locations(forward.get("location_json"))
        if locations:
            for item in locations:
                block.add_entry(self._build_forward_location(item))
            return block

        location = NgxBlock("location", "/")
        self._add_forward_params(location, raw_params, 1)
        location.add_entry(NgxParam("proxy_pass $scheme://$http_host$request_uri"))
        if not expanded:
            overrides = self._forward_param_names(raw_params)
            next_upstream = _s(forward.get("next_upstream")).strip()
            if next_upstream:
                if "proxy_next_upstream" not in overrides:
                    location.add_entry(NgxParam("proxy_next_upstream " + next_upstream))
                if "proxy_next_upstream_tries" not in overrides:
                    location.add_entry(
                        NgxParam(f"proxy_next_upstream_tries {max(1, _int(forward.get('next_tries'), 2))}")
                    )
                if "proxy_next_upstream_timeout" not in overrides:
                    location.add_entry(
                        NgxParam(
                            f"proxy_next_upstream_timeout {max(1, _int(forward.get('next_timeout'), 10))}s"
                        )
                    )
        self._add_forward_params(location, raw_params, 0)
        block.add_entry(location)
        return block

    def _build_forward_location(self, item: dict) -> NgxBlock:
        """按 location_json 里的一条路径生成 location（参数表为准，proxy_pass 单独配置）。"""
        path = _s(item.get("path") or "/")
        raw_params = item.get("params") or []
        proxy_pass = (
            _s(item.get("proxyPass") if item.get("proxyPass") is not None else item.get("proxy_pass"))
            .strip()
            or "$scheme://$http_host$request_uri"
        )
        location = NgxBlock("location", path)
        self._add_forward_params(location, raw_params, 1)
        location.add_entry(NgxParam("proxy_pass " + proxy_pass))
        self._add_forward_params(location, raw_params, 0)
        return location

    @staticmethod
    def _forward_locations(raw: object) -> list[dict]:
        if not raw:
            return []
        if isinstance(raw, list):
            rows = raw
        else:
            try:
                rows = json.loads(str(raw))
            except (TypeError, ValueError):
                return []
        if not isinstance(rows, list):
            return []
        return [row for row in rows if isinstance(row, dict) and str(row.get("path") or "").strip()]

    @staticmethod
    def _forward_param_rows(raw: object) -> list[dict]:
        if not raw:
            return []
        if isinstance(raw, list):
            return [row for row in raw if isinstance(row, dict)]
        try:
            rows = json.loads(str(raw))
        except (TypeError, ValueError):
            return []
        if not isinstance(rows, list):
            return []
        return [row for row in rows if isinstance(row, dict)]

    @staticmethod
    def _forward_param_names(raw: object) -> set[str]:
        """参数表里的指令名（小写），用来判断哪些自动生成的 location 指令被覆盖。"""
        names: set[str] = set()
        for row in ConfBuilder._forward_param_rows(raw):
            name = str(row.get("name") or "").strip().lower()
            if name and name not in {RAW_PARAM, FORWARD_PARAMS_EXPANDED}:
                names.add(name)
        return names

    def _add_forward_params(self, block: NgxBlock, raw: object, position: int) -> None:
        for row in self._forward_param_rows(raw):
            if (1 if str(row.get("position") or "0") == "1" else 0) != position:
                continue
            name = str(row.get("name") or "").strip()
            value = str(row.get("value") or "")
            if not name:
                continue
            # proxy_pass 必须使用带变量的固定写法；标记行不写进配置
            if name in {"proxy_pass", FORWARD_PARAMS_EXPANDED}:
                continue
            if name == RAW_PARAM:
                block.add_entry(NgxRaw(value))
            else:
                block.add_entry(NgxParam((name + " " + value).strip()))

    def _add_forward_listen(self, block: NgxBlock, forward: Row, reuseport: bool = True) -> None:
        """正向代理的监听：逐绑定 emit，支持 per-IP 与端口范围。"""
        # Windows 版 nginx 不支持 reuseport，强行写入会导致 nginx -t 失败
        suffix = " reuseport" if reuseport and not capabilities.is_windows() else ""
        for binding in bindings_of(forward, "forward"):
            host = binding["ip"]
            prefix = "listen " + (host + ":" if host else "")
            block.add_entry(NgxParam(prefix + binding["port"] + suffix))

    def _add_basic_auth(self, block: NgxBlock, password_id) -> None:
        if not _not_empty(password_id):
            return
        password = self.repo.by_id(T.password, password_id)
        if password is None:
            return
        block.add_entry(NgxParam('auth_basic "' + _s(password["descr"]) + '"'))
        block.add_entry(NgxParam("auth_basic_user_file " + _s(password["path"])))

    def _build_location(self, location: Row, server: Row, *, params: list[Row] | None = None) -> NgxBlock:
        block = NgxBlock("location", _s(location["path"]))
        self._add_descr(block, location["descr"])

        location_params = params if params is not None else self.repo.params_for(_s(location["id"]), "location")
        for param in location_params:
            if _int(param["position"], -1) == 1:
                self._add_param(block, param)

        location_type = _int(location["type"])
        if location_type in (0, 2):
            if location_type == 0:
                block.add_entry(NgxParam("proxy_pass " + _s(location["value"])))
            else:
                upstream = self.repo.by_id(T.upstream, location["upstream_id"])
                if upstream is not None:
                    path = _s(location["upstream_path"]) if location["upstream_path"] is not None else ""
                    block.add_entry(
                        NgxParam(
                            "proxy_pass "
                            + _s(location["upstream_type"])
                            + "://"
                            + _s(upstream["name"])
                            + path
                        )
                    )

            if _int(location["websocket"]) == 1:
                block.add_entry(NgxParam("proxy_http_version 1.1"))
                block.add_entry(NgxParam("proxy_set_header Upgrade $http_upgrade"))
                block.add_entry(NgxParam('proxy_set_header Connection "upgrade"'))

            if _int(location["cros"]) == 1:
                block.add_entry(NgxParam("add_header Access-Control-Allow-Origin *"))
                block.add_entry(NgxParam("add_header Access-Control-Allow-Methods *"))
                block.add_entry(NgxParam("add_header Access-Control-Allow-Headers *"))
                block.add_entry(NgxParam("add_header Access-Control-Allow-Credentials true"))
                if_block = NgxBlock("if ($request_method = 'OPTIONS')")
                if_block.add_entry(NgxParam("return 204"))
                block.add_entry(if_block)

        elif location_type == 1:
            root_path = handle_path(location["root_path"])
            if location["root_type"] is not None and _s(location["root_type"]) == "alias":
                block.add_entry(NgxParam("alias " + _s(root_path)))
            else:
                block.add_entry(NgxParam("root " + _s(root_path)))

            if _not_empty(location["root_page"]):
                block.add_entry(NgxParam("index " + _s(location["root_page"])))

        elif location_type == 4:
            suffix = "$request_uri" if _int(location["return_path"]) == 1 else ""
            block.add_entry(NgxParam("return 301 " + _s(location["return_url"]) + suffix))

        for param in location_params:
            if _int(param["position"], 0) == 0:
                self._add_param(block, param)

        return block

    # ------------------------------------------------------------ upstream
    def _build_http_upstream(
        self,
        upstream: Row,
        *,
        nodes: list[Row] | None = None,
        params: list[Row] | None = None,
    ) -> NgxBlock:
        block = NgxBlock("upstream " + _s(upstream["name"]).strip())
        self._add_descr(block, upstream["descr"])

        if _not_empty(upstream["tactics"]):
            block.add_entry(NgxParam(_s(upstream["tactics"])))

        if params is None:
            params = self.repo.params_for(_s(upstream["id"]), "upstream")
        for param in params:
            if _int(param["position"], -1) == 1:
                self._add_param(block, param)

        if nodes is None:
            nodes = self.repo.upstream_servers(_s(upstream["id"]))
        for node in nodes:
            if _int(node["enable"]) == 1:
                block.add_entry(NgxParam("server " + self.build_node_str(node)))

        for param in params:
            if _int(param["position"], 0) == 0:
                self._add_param(block, param)

        return block

    def build_upstream_block(
        self,
        upstream: Row,
        *,
        nodes: list[Row] | None = None,
        params: list[Row] | None = None,
    ) -> NgxBlock:
        block = NgxBlock("upstream " + _s(upstream["name"]))
        self._add_descr(block, upstream["descr"])

        if _not_empty(upstream["tactics"]):
            block.add_entry(NgxParam(_s(upstream["tactics"])))

        if nodes is None:
            nodes = self.repo.upstream_servers(_s(upstream["id"]))
        for node in nodes:
            if _int(node["enable"]) == 1:
                block.add_entry(NgxParam("server " + self.build_node_str(node)))

        if params is None:
            params = self.repo.params_for(_s(upstream["id"]), "upstream")
        for param in params:
            self._add_param(block, param)

        return block

    def build_upstream_preview(
        self,
        upstream: Row,
        nodes: list[Row],
        params: list[Row],
        *,
        decompose: bool = False,
    ) -> dict:
        """生成"未保存的负载均衡"的配置预览，不写库、不落地。

        HTTP 型 upstream 位于 http 块（参数按 position 前置/追加）；
        TCP/UDP 型位于 stream 块（参数统一追加在节点之后）。
        返回结构与 ``build_preview`` 一致，供前端预览面板直接消费。
        """
        conf_ext = ConfExt()
        if _int(upstream["proxy_type"]) == 1:
            block = self.build_upstream_block(upstream, nodes=nodes, params=params)
        else:
            block = self._build_http_upstream(upstream, nodes=nodes, params=params)

        if decompose:
            filename = self._add_conf_file_block(
                conf_ext, f"upstreams.{_s(upstream['name'])}.conf", block
            )
            files = [{"name": item.name, "conf": item.conf} for item in conf_ext.file_list]
            primary_name = filename.split("/", 1)[1]
            primary = next((item for item in files if item["name"] == primary_name), files[0])
            return {
                "fileName": primary["name"],
                "conf": primary["conf"],
                "files": files,
                "include": filename,
                "main": f"include {filename};",
                "decompose": True,
            }

        text = self._build_str_block(block)
        return {
            "fileName": "nginx.conf",
            "conf": text,
            "files": [],
            "include": None,
            "main": text,
            "decompose": False,
        }

    def build_node_str(self, node: Row) -> str:
        server = _s(node["server"])
        if ":" in server:
            server = "[" + server + "]"

        conf = server + ":" + _s(node["port"])
        if node["weight"] is not None:
            conf += " weight=" + _java_s(node["weight"])
        if node["fail_timeout"] is not None:
            conf += " fail_timeout=" + _java_s(node["fail_timeout"]) + "s"
        if node["max_fails"] is not None:
            conf += " max_fails=" + _java_s(node["max_fails"])
        if node["max_conns"] is not None:
            conf += " max_conns=" + _java_s(node["max_conns"])
        if _java_s(node["status"]) != "none":
            conf += " " + _java_s(node["status"])
        if node["param"] is not None:
            conf += " " + _s(node["param"])
        return conf

    # ------------------------------------------------------------ 监听端口
    def _process_port(self, listen: str) -> list[int]:
        ports: list[int] = []
        for part in listen.split(","):
            ranges = part.split("-")
            if len(ranges) == 2:
                start, end = int(ranges[0]), int(ranges[1])
                step = 1 if start <= end else -1
                ports.extend(range(start, end + step, step))
            else:
                ports.append(int(part))
        return ports

    def _split_listen(self, listen: str) -> tuple[str | None, list[int]]:
        if ":" in listen:
            index = listen.rfind(":")
            return listen[:index], self._process_port(listen[index + 1:])
        return None, self._process_port(listen)

    def _http_listen_port(self, server: Row, block: NgxBlock, ipv6: bool) -> None:
        bindings = bindings_of(server, "http")
        https = [b for b in bindings if b["ssl"]]
        main = https or bindings
        for binding in main:
            host = binding["ip"]
            if ipv6:
                listen_key = "listen [::]:"
            elif host:
                listen_key = "listen " + host + ":"
            else:
                listen_key = "listen "
            value = listen_key + binding["port"]
            if _int(server["def"]) == 1:
                value += " default_server"
            if _int(server["proxy_protocol"]) == 1:
                value += " proxy_protocol"
            if binding["ssl"]:
                value += " ssl"
                if _int(server["http2"]) == 1:  # http2 旧版写法
                    value += " http2"
            block.add_entry(NgxParam(value))

    def _http_plain_listen(self, server: Row, block: NgxBlock, ipv6: bool) -> None:
        """HTTP 监听（共用 server 时为 plain listen，否则用于单独跳转 server）。"""
        bindings = [b for b in bindings_of(server, "http") if not b["ssl"]]
        if not bindings:
            host, ports = self._split_listen(_s(server["rewrite_listen"]))
            bindings = [{"ip": host or "", "port": str(port), "ssl": 0} for port in ports]
        for binding in bindings:
            host = binding["ip"]
            if ipv6:
                listen_key = "listen [::]:"
            elif host:
                listen_key = "listen " + host + ":"
            else:
                listen_key = "listen "
            block.add_entry(NgxParam(listen_key + binding["port"]))

    def _tcp_listen_port(self, server: Row, block: NgxBlock, ipv6: bool) -> None:
        for binding in bindings_of(server, "stream"):
            host = binding["ip"]
            if ipv6:
                listen_key = "listen [::]:"
            elif host:
                listen_key = "listen " + host + ":"
            else:
                listen_key = "listen "
            value = listen_key + binding["port"]
            if _int(server["proxy_protocol"]) == 1:
                value += " proxy_protocol"
            if "udp" in binding:
                is_udp = bool(binding.get("udp"))
            else:
                is_udp = _int(server["proxy_type"]) == 2
            if is_udp:
                value += " udp"
            if binding["ssl"]:
                value += " ssl"
            # 旧数据没有 reuseport 列时按关闭处理，避免升级后自动改变已有监听配置
            if _bool(server.get("reuseport")) and not capabilities.is_windows():
                value += " reuseport"
            block.add_entry(NgxParam(value))

    # ------------------------------------------------------------ SSL
    def _set_server_ssl(self, server: Row, block: NgxBlock, params: list[Row] | None = None) -> None:
        if _int(server["ssl"]) != 1:
            return

        if _not_empty(server["pem"]) and _not_empty(server["key"]):
            block.add_entry(NgxParam("ssl_certificate " + _s(handle_path(server["pem"]))))
            block.add_entry(NgxParam("ssl_certificate_key " + _s(handle_path(server["key"]))))
            if _not_empty(server["protocols"]):
                block.add_entry(NgxParam("ssl_protocols " + _s(server["protocols"])))

        overrides: dict[str, str] = {}
        for param in params or []:
            name = _s(param["name"]).strip()
            if name in SSL_DEFAULT_PARAMS:
                overrides[name] = _s(param["value"]).strip()

        timeout = overrides.get("ssl_session_timeout") or "5m"
        ciphers = _s(server.get("ssl_ciphers")).strip() or overrides.get("ssl_ciphers") or DEFAULT_SSL_CIPHERS
        prefer = overrides.get("ssl_prefer_server_ciphers") or "on"
        block.add_entry(NgxParam("ssl_session_timeout " + timeout))
        block.add_entry(NgxParam("ssl_ciphers " + ciphers))
        block.add_entry(NgxParam("ssl_prefer_server_ciphers " + prefer))

    @staticmethod
    def _should_redirect(server: Row) -> bool:
        return _int(server["proxy_type"]) == 0 and _int(server["ssl"]) == 1 and _int(server["rewrite"]) == 1

    @staticmethod
    def _should_share_http(server: Row) -> bool:
        return (
            _int(server["proxy_type"]) == 0
            and _int(server["ssl"]) == 1
            and _int(server["http_share"]) == 1
            and _not_empty(server["rewrite_listen"])
        )

    @staticmethod
    def _redirect_target(server: Row) -> str:
        port = ConfBuilder._replace_ip(_s(server["listen"]))
        suffix = "" if port in {"", "443"} else ":" + port
        return "https://$host" + suffix + "$request_uri"

    @staticmethod
    def _add_redirect_if(server: Row, block: NgxBlock) -> None:
        if_block = NgxBlock("if ($scheme = http)")
        if_block.add_entry(NgxParam("return 301 " + ConfBuilder._redirect_target(server)))
        block.add_entry(if_block)

    def build_redirect_block(self, server: Row) -> NgxBlock:
        """单独的 HTTP server：只负责 301 到 HTTPS 主端口。"""
        block = NgxBlock("server")
        listen = _s(server["rewrite_listen"]).strip()
        if _not_empty(listen):
            self._http_plain_listen(server, block, False)
            if _int(server["ipv6"]) == 1:
                self._http_plain_listen(server, block, True)
        name = _s(server["server_name"]).strip()
        if name:
            block.add_entry(NgxParam("server_name " + name))
        block.add_entry(NgxParam("return 301 " + self._redirect_target(server)))
        return block

    @staticmethod
    def _replace_ip(listen: str) -> str:
        """取监听地址里的端口；多端口时用第一个，避免生成 https://host:443,8443。"""
        value = listen.split(",")[0].strip()
        if ":" in value:
            return value.rsplit(":", 1)[1]
        return value

    # ------------------------------------------------------------ 黑白名单
    def _build_deny_allow(
        self,
        block: NgxBlock,
        type_: str,
        conf_ext: ConfExt,
        *,
        server_override: Row | None = None,
    ) -> bool:
        if type_ == "http":
            value = _int(self.repo.setting("denyAllow"), 0)
            deny_id = self.repo.setting("denyId")
            allow_id = self.repo.setting("allowId")
        elif type_ == "stream":
            value = _int(self.repo.setting("denyAllowStream"), 0)
            deny_id = self.repo.setting("denyIdStream")
            allow_id = self.repo.setting("allowIdStream")
        else:
            server = server_override if server_override is not None else self.repo.by_id(T.server, id_)
            if server is None:
                return False
            value = _int(server["deny_allow"], 0)
            deny_id = server["deny_id"]
            allow_id = server["allow_id"]

        lines: list[str] = []
        file_key = ""
        if value == 1:  # 黑名单
            deny = self.repo.by_id(T.deny_allow, deny_id)
            if deny is not None and deny["ip"] is not None:
                for ip in _java_split(_s(deny["ip"])):
                    lines.append("deny " + ip.strip() + ";")
            lines.append("allow all;")
            file_key = "deny." + (_s(deny_id).strip() or "none")
        elif value == 2:  # 白名单
            allow = self.repo.by_id(T.deny_allow, allow_id)
            if allow is not None and allow["ip"] is not None:
                for ip in _java_split(_s(allow["ip"])):
                    lines.append("allow " + ip.strip() + ";")
            lines.append("deny all;")
            file_key = "allow." + (_s(allow_id).strip() or "none")
        elif value == 3:  # 黑白名单
            allow = self.repo.by_id(T.deny_allow, allow_id)
            if allow is not None and allow["ip"] is not None:
                for ip in _java_split(_s(allow["ip"])):
                    lines.append("allow " + ip.strip() + ";")
            deny = self.repo.by_id(T.deny_allow, deny_id)
            if deny is not None and deny["ip"] is not None:
                for ip in _java_split(_s(deny["ip"])):
                    lines.append("deny " + ip.strip() + ";")
            file_key = (
                "allow."
                + (_s(allow_id).strip() or "none")
                + ".deny."
                + (_s(deny_id).strip() or "none")
            )

        if file_key:
            # 同一份名单 + 同一模式共用一个文件，避免每个引用它的 server 各生成一份
            filename = self._add_shared_conf_file_lines(conf_ext, f"acl.{file_key}.conf", lines)
            block.add_entry(NgxParam("include " + filename))
            return True
        return False

    # ------------------------------------------------------------ 参数
    def _add_param(self, block: NgxBlock, param: Row) -> None:
        if _s(param["name"]) == RAW_PARAM:
            text = _s(param["value"])
            if text.strip():
                block.add_entry(NgxRaw(text))
            return
        if _empty(param["template_value"]):
            text = self._param_text(param)
            if text.strip():
                block.add_entry(NgxParam(text))
        else:
            for sub in self.repo.template_params(_s(param["template_value"])):
                text = self._param_text(sub)
                if text.strip():
                    block.add_entry(NgxParam(text))

    @staticmethod
    def _param_text(param: Row) -> str:
        name = _s(param["name"])
        if _not_empty(name.strip()):
            name = name.strip() + " "
        return name + _s(param["value"]).strip()

    @staticmethod
    def _add_descr(block: NgxBlock, descr) -> None:
        if _not_empty(descr):
            for line in _java_split(_s(descr)):
                block.add_entry(NgxParam("# " + line))

    # ------------------------------------------------------------ conf.d 文件
    @staticmethod
    def _conf_file_name(name: str) -> str:
        return _FILE_UNSAFE.sub("_", name.replace(" ", "_"))

    @staticmethod
    def forward_file_name(listen) -> str:
        """正向代理拆分文件名：``forward.<监听地址>.conf``，名称只是页面标签。"""
        suffix = _s(listen).strip() or "forward"
        return ConfBuilder._conf_file_name(f"forward.{suffix}.conf")

    def _build_str_block(self, block: NgxBlock) -> str:
        return handle_conf(self._dumper.dump_block(block)) or ""

    def _add_conf_file_block(self, conf_ext: ConfExt, name: str, block: NgxBlock) -> str:
        return self._add_conf_file(conf_ext, name, self._build_str_block(block))

    def _add_conf_file_lines(self, conf_ext: ConfExt, name: str, lines: list[str]) -> str:
        return self._add_conf_file(conf_ext, name, "\n".join(lines))

    def _add_shared_conf_file_lines(
        self, conf_ext: ConfExt, name: str, lines: list[str]
    ) -> str:
        """同名文件只保留一份内容；共享 ACL 文件重复引用时不再追加内容。"""
        name = self._conf_file_name(name)
        if not any(item.name == name for item in conf_ext.file_list):
            conf_ext.file_list.append(ConfFile(name=name, conf="\n".join(lines)))
        return "conf.d/" + name

    def _add_conf_file(self, conf_ext: ConfExt, name: str, content: str) -> str:
        name = self._conf_file_name(name)
        for conf_file in conf_ext.file_list:
            if conf_file.name == name:
                conf_file.conf = conf_file.conf + "\n" + content
                return "conf.d/" + name

        conf_ext.file_list.append(ConfFile(name=name, conf=content))
        return "conf.d/" + name

    @staticmethod
    def _no_contain(block: NgxBlock, param: NgxParam) -> bool:
        return all(str(entry) != str(param) for entry in block.entries)
