"""反向代理 / 负载均衡 / 参数三件的 API 测试。

这些用例覆盖前端最常用的写入链路：
列表 -> 详情 -> 整体保存 -> 配置生成结果。
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient


def _server_payload(**overrides) -> dict:
    payload = {
        "serverName": "py.a.com",
        "listen": "8088",
        "ssl": 0,
        "http2": 0,
        "enable": True,
        "descr": "Python 站点",
        "proxyType": 0,
    }
    payload.update(overrides)
    return payload


def test_server_crud_flow(auth_client: TestClient) -> None:
    client = auth_client

    # 新增
    saved = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(_server_payload(), ensure_ascii=False),
            "serverParamJson": json.dumps([{"name": "client_max_body_size", "value": "10m"}]),
            "locationJson": json.dumps(
                [
                    {
                        "path": "/",
                        "type": 0,
                        "value": "http://127.0.0.1:9000/",
                        "header": 1,
                        "locationParamJson": json.dumps(
                            [{"name": "proxy_read_timeout", "value": "30s"}]
                        ),
                    }
                ]
            ),
        },
    ).json()
    assert saved["success"] is True

    # 列表
    page = client.post("/api/server/getPage", data={"current": 1, "limit": 10, "keywords": "py.a.com"}).json()
    assert page["success"] is True
    assert page["obj"]["count"] == 1
    record = page["obj"]["records"][0]
    assert record["serverName"] == "py.a.com"
    assert record["enable"] is True
    assert record["ssl"] == 0
    assert record["targetSummary"] == "/ → http://127.0.0.1:9000/"
    assert record["targetItems"] == [{"path": "/", "target": "http://127.0.0.1:9000/", "type": 0}]
    server_id = record["id"]

    # 详情：location 与参数都要带上
    detail = client.post("/adminPage/server/detail", data={"id": server_id}).json()["obj"]
    assert detail["server"]["descr"] == "Python 站点"
    assert detail["server"]["protocols"] == "TLSv1.2 TLSv1.3"
    assert len(detail["locationList"]) == 1
    assert "proxy_read_timeout" in detail["locationList"][0]["locationParamJson"]
    assert len(json.loads(detail["paramJson"])) == 1
    location_id = detail["locationList"][0]["id"]

    # 生成结果
    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "server_name py.a.com;" in conf
    assert "listen 8088;" in conf
    assert "client_max_body_size 10m;" in conf
    assert "proxy_read_timeout 30s;" in conf
    assert "location / {" in conf

    # 编辑：改描述、停用、替换 location（旧 location 应被删除）
    edited = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(_server_payload(id=server_id, descr="改过的描述", enable=False), ensure_ascii=False),
            "serverParamJson": "[]",
            "locationJson": json.dumps([{"path": "/api/", "type": 0, "value": "http://127.0.0.1:9001/"}]),
        },
    ).json()
    assert edited["success"] is True

    detail = client.post("/adminPage/server/detail", data={"id": server_id}).json()["obj"]
    assert detail["server"]["descr"] == "改过的描述"
    assert [loc["path"] for loc in detail["locationList"]] == ["/api/"]
    assert detail["paramJson"] == "[]"
    page = client.post("/api/server/getPage", data={"current": 1, "limit": 10}).json()["obj"]
    assert page["records"][0]["targetSummary"] == "/api/ → http://127.0.0.1:9001/"

    # 旧的 location 记录确实没了
    locations = client.post("/api/server/getLocationByServerId", data={"serverId": server_id}).json()["obj"]
    assert all(loc["id"] != location_id for loc in locations)

    # 停用后不再出现在生成结果里
    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "py.a.com" not in conf

    # 启用开关 + 删除
    assert client.post("/adminPage/server/setEnable", data={"id": server_id, "enable": "true"}).json()["success"]
    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "py.a.com" in conf

    assert client.post("/adminPage/server/del", data={"id": server_id}).json()["success"]
    assert client.post("/api/server/getPage", data={"current": 1, "limit": 10}).json()["obj"]["count"] == 0


def test_server_http_share_persists(auth_client: TestClient) -> None:
    client = auth_client
    result = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "share.a.com",
                    "listen": "443",
                    "ssl": 1,
                    "rewrite": 1,
                    "rewriteListen": "80",
                    "httpShare": 1,
                    "http2": 2,
                    "pem": "/data/cert/share.a.com/fullchain.pem",
                    "key": "/data/cert/share.a.com/key.pem",
                    "enable": True,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": json.dumps(
                [{"path": "/", "type": 0, "value": "http://127.0.0.1:8080/"}]
            ),
        },
    ).json()
    assert result["success"] is True

    page = client.post("/api/server/getPage", data={"current": 1, "limit": 10, "keywords": "share.a.com"}).json()
    record = page["obj"]["records"][0]
    detail = client.post("/adminPage/server/detail", data={"id": record["id"]}).json()["obj"]
    assert detail["server"]["httpShare"] == 1

    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "if ($scheme = http)" in conf
    assert "listen 80;" in conf
    assert "http2 on;" in conf


def test_http_listen_with_ip(auth_client: TestClient) -> None:
    """HTTP 端口也支持单独指定监听 IP（rewriteListen 存 host:port）。"""
    client = auth_client
    location_json = json.dumps([{"path": "/", "type": 0, "value": "http://127.0.0.1:8080/"}])
    saved = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "httpip.a.com",
                    "listen": "127.0.0.1:443",
                    "ssl": 1,
                    "rewrite": 1,
                    "rewriteListen": "127.0.0.1:80",
                    "pem": "/data/cert/httpip.a.com/fullchain.pem",
                    "key": "/data/cert/httpip.a.com/key.pem",
                    "enable": True,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": location_json,
        },
    ).json()
    assert saved["success"] is True

    page = client.post("/api/server/getPage", data={"current": 1, "limit": 10, "keywords": "httpip.a.com"}).json()
    detail = client.post("/adminPage/server/detail", data={"id": page["obj"]["records"][0]["id"]}).json()["obj"]
    assert detail["server"]["rewriteListen"] == "127.0.0.1:80"

    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "listen 127.0.0.1:443 ssl;" in conf
    assert "listen 127.0.0.1:80;" in conf

    # 端口冲突判断要忽略 IP 前缀
    conflict = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "httpip2.a.com",
                    "listen": "127.0.0.1:443",
                    "ssl": 1,
                    "rewrite": 1,
                    "rewriteListen": "127.0.0.1:443",
                    "enable": True,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": location_json,
        },
    ).json()
    assert conflict["success"] is False
    assert "不能与监听端口相同" in conflict["msg"]

    # 只写 IP 不写端口：保存时直接拒绝，避免生成配置时才报错
    missing_port = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "httpip3.a.com",
                    "listen": "443",
                    "ssl": 1,
                    "rewrite": 1,
                    "rewriteListen": "127.0.0.1",
                    "enable": True,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": location_json,
        },
    ).json()
    assert missing_port["success"] is False
    assert "需为 1–65535 的数字" in missing_port["msg"]


def test_reject_redirect_port_conflict(auth_client: TestClient) -> None:
    client = auth_client
    result = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "conflict.a.com",
                    "listen": "443",
                    "ssl": 1,
                    "rewrite": 1,
                    "rewriteListen": "443",
                    "enable": True,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert result["success"] is False
    assert "不能与监听端口相同" in result["msg"]


def test_import_server_files(auth_client: TestClient) -> None:
    client = auth_client
    first = """
server {
    listen 8097;
    server_name upload.a.com;
    location / { proxy_pass http://127.0.0.1:9002; }
}
"""
    second = """
http {
    server {
        listen 8098;
        server_name upload.b.com;
        location / { proxy_pass http://127.0.0.1:9003; }
    }
}
"""
    result = client.post(
        "/adminPage/server/importFiles",
        files=[
            ("files", ("first.conf", first.encode("utf-8"), "text/plain")),
            ("files", ("second.conf", second.encode("utf-8"), "text/plain")),
        ],
    ).json()
    assert result["success"] is True
    assert result["obj"] == {"count": 2, "files": 2, "skipped": []}

    page = client.post("/api/server/getPage", data={"current": 1, "limit": 10}).json()["obj"]
    names = {row["serverName"] for row in page["records"]}
    assert names == {"upload.a.com", "upload.b.com"}


def test_import_server_files_without_server(auth_client: TestClient) -> None:
    result = auth_client.post(
        "/adminPage/server/importFiles",
        files=[("files", ("empty.conf", b"http { include mime.types; }", "text/plain"))],
    ).json()
    assert result["success"] is False
    assert "没有解析到 server" in result["msg"]


def test_import_preserves_if_blocks(auth_client: TestClient) -> None:
    client = auth_client
    conf = r"""
server {
    listen 8099;
    server_name raw.a.com;

    if ($request_filename ~* ^.*?\.(pdf|zip|docx|txt)$) {
        add_header Content-Disposition attachment;
        add_header Content-Type application/octet-stream;
    }

    if ($allow_visit != yes ) {
        return 403;
    }
    if ($request_method !~ ^(GET|HEAD|POST)$) {
        return 403;
    }

    location / {
        if ($allow_cros = 0) {
            return 403;
        }
        proxy_pass http://127.0.0.1:9004;
    }
}
"""
    result = client.post(
        "/adminPage/server/importFiles",
        files=[("files", ("raw.conf", conf.encode("utf-8"), "text/plain"))],
    ).json()
    assert result["success"] is True
    assert result["obj"]["count"] == 1

    generated = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert r"if ($request_filename ~* ^.*?\.(pdf|zip|docx|txt)$) {" in generated
    assert "add_header Content-Disposition attachment;" in generated
    assert "add_header Content-Type application/octet-stream;" in generated
    assert "if ($allow_visit != yes ) {" in generated
    assert "if ($request_method !~ ^(GET|HEAD|POST)$) {" in generated
    assert "if ($allow_cros = 0) {" in generated
    assert generated.count("return 403;") == 3


def test_server_ssl_ciphers_roundtrip(auth_client: TestClient) -> None:
    client = auth_client
    result = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(
                {
                    "serverName": "ciphers.save",
                    "listen": "8443",
                    "ssl": 1,
                    "pem": "/data/cert/ciphers.save/fullchain.pem",
                    "key": "/data/cert/ciphers.save/key.pem",
                    "protocols": "TLSv1.2 TLSv1.3",
                    "sslCiphers": "ECDHE-RSA-AES128-GCM-SHA256:!aNULL",
                    "enable": True,
                }
            ),
            "serverParamJson": "[]",
            "locationJson": "[]",
        },
    ).json()
    assert result["success"] is True

    page = client.post("/api/server/getPage", data={"current": 1, "limit": 10, "keywords": "ciphers.save"}).json()
    server_id = page["obj"]["records"][0]["id"]
    detail = client.post("/adminPage/server/detail", data={"id": server_id}).json()["obj"]
    assert detail["server"]["sslCiphers"] == "ECDHE-RSA-AES128-GCM-SHA256:!aNULL"

    generated = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "ssl_ciphers ECDHE-RSA-AES128-GCM-SHA256:!aNULL;" in generated


def test_import_skips_duplicate_listen_and_domain(auth_client: TestClient) -> None:
    conf = """
server {
    listen 8443;
    server_name dup.a.com;
    location / { proxy_pass http://127.0.0.1:9006; }
}
server {
    listen 8443;
    server_name dup.b.com;
    location / { proxy_pass http://127.0.0.1:9007; }
}
"""
    first = auth_client.post(
        "/adminPage/server/importFiles",
        files=[("files", ("dup.conf", conf.encode("utf-8"), "text/plain"))],
    ).json()
    assert first["success"] is True
    assert first["obj"]["count"] == 2
    assert first["obj"]["skipped"] == []

    second = auth_client.post(
        "/adminPage/server/importFiles",
        files=[("files", ("dup.conf", conf.encode("utf-8"), "text/plain"))],
    ).json()
    assert second["success"] is True
    assert second["obj"]["count"] == 0
    assert len(second["obj"]["skipped"]) == 2
    assert {item["name"] for item in second["obj"]["skipped"]} == {"dup.a.com", "dup.b.com"}

    page = auth_client.post("/api/server/getPage", data={"current": 1, "limit": 10}).json()["obj"]
    assert page["count"] == 2

    # 同域名不同端口不是重复
    other_port = auth_client.post(
        "/adminPage/server/importFiles",
        files=[
            (
                "files",
                (
                    "port.conf",
                    b"server { listen 8088; server_name dup.a.com; location / { proxy_pass http://127.0.0.1:9008; } }",
                    "text/plain",
                ),
            )
        ],
    ).json()
    assert other_port["success"] is True
    assert other_port["obj"]["count"] == 1
    assert other_port["obj"]["skipped"] == []


def test_import_preserves_quoted_values(auth_client: TestClient) -> None:
    conf = r"""
server {
    listen 8087;
    server_name quote.a.com;
    add_header X 'a"b';
    add_header Y 'hello world';
    add_header Z 'SAMEORIGIN';
    add_header W "double value";
    location / {
        proxy_pass http://127.0.0.1:9004;
    }
}
"""
    result = auth_client.post(
        "/adminPage/server/importFiles",
        files=[("files", ("quote.conf", conf.encode("utf-8"), "text/plain"))],
    ).json()
    assert result["success"] is True

    generated = auth_client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "add_header X 'a\"b';" in generated
    assert "add_header Y 'hello world';" in generated
    assert "add_header Z 'SAMEORIGIN';" in generated
    assert 'add_header W "double value";' in generated


def test_import_orders_dynamic_before_static(auth_client: TestClient) -> None:
    conf = r"""
server {
    listen 8086;
    server_name order.a.com;

    location /static/ {
        root /var/www/static;
    }
    location / {
        proxy_pass http://127.0.0.1:9000;
    }
    location /api/ {
        proxy_pass http://127.0.0.1:9001;
    }
    location ~* \.(jpg|png)$ {
        proxy_pass http://127.0.0.1:9002;
    }
    location ^~ /assets/ {
        proxy_pass http://127.0.0.1:9003;
    }
    location = /login {
        proxy_pass http://127.0.0.1:9004;
    }
    location /api/v2/ {
        proxy_pass http://127.0.0.1:9005;
    }
}
"""
    result = auth_client.post(
        "/adminPage/server/importFiles",
        files=[("files", ("order.conf", conf.encode("utf-8"), "text/plain"))],
    ).json()
    assert result["success"] is True

    page = auth_client.post(
        "/api/server/getPage", data={"current": 1, "limit": 10, "keywords": "order.a.com"}
    ).json()
    server_id = page["obj"]["records"][0]["id"]
    detail = auth_client.post("/adminPage/server/detail", data={"id": server_id}).json()["obj"]
    assert [item["path"] for item in detail["locationList"]] == [
        "= /login",
        "^~ /assets/",
        r"~* \.(jpg|png)$",
        "/api/v2/",
        "/api/",
        "/",
        "/static/",
    ]


def test_upstream_crud_flow(auth_client: TestClient) -> None:
    client = auth_client

    saved = client.post(
        "/adminPage/upstream/addOver",
        data={
            "upstreamJson": json.dumps({"name": "py_up", "tactics": "", "proxyType": 0}),
            "upstreamServerJson": json.dumps(
                [
                    {"server": "127.0.0.1", "port": 9000, "status": "none", "enable": 1},
                    {"server": "127.0.0.1", "port": 9001, "weight": 2, "status": "backup", "enable": 1},
                ]
            ),
            "upstreamParamJson": json.dumps([{"name": "keepalive", "value": "32"}]),
        },
    ).json()
    assert saved["success"] is True

    page = client.post("/api/upstream/getPage", data={"current": 1, "limit": 10}).json()["obj"]
    assert page["count"] == 1
    upstream_id = page["records"][0]["id"]
    assert len(page["records"][0]["nodeItems"]) == 2
    assert page["records"][0]["nodeItems"][0]["server"] == "127.0.0.1"

    detail = client.post("/adminPage/upstream/detail", data={"id": upstream_id}).json()["obj"]
    assert detail["upstream"]["name"] == "py_up"
    assert len(detail["upstreamServerList"]) == 2
    assert len(json.loads(detail["paramJson"])) == 1

    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "upstream py_up {" in conf
    assert "server 127.0.0.1:9000;" in conf
    assert "server 127.0.0.1:9001 weight=2 backup;" in conf
    assert "keepalive 32;" in conf

    # max_conns 超出范围时拒绝保存，避免超大数字被序列化后静默丢失
    invalid_conns = client.post(
        "/adminPage/upstream/addOver",
        data={
            "upstreamJson": json.dumps({"name": "py_up_bad_conns", "tactics": "", "proxyType": 0}),
            "upstreamServerJson": json.dumps(
                [{"server": "127.0.0.1", "port": 9002, "maxConns": 2000000000000000000000, "enable": 1}]
            ),
            "upstreamParamJson": "[]",
        },
    ).json()
    assert invalid_conns["success"] is False
    assert "max_conns" in invalid_conns["msg"]

    # 重名不允许保存
    duplicate = client.post(
        "/adminPage/upstream/addOver",
        data={
            "upstreamJson": json.dumps({"name": "py_up", "tactics": "", "proxyType": 0}),
            "upstreamServerJson": "[]",
            "upstreamParamJson": "[]",
        },
    ).json()
    assert duplicate["success"] is False
    assert "重名" in duplicate["msg"]

    assert client.post("/api/upstream/delete", data={"id": upstream_id}).json()["success"]
    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "py_up" not in conf


def test_import_server_conf(auth_client: TestClient, tmp_path) -> None:  # noqa: ANN001
    client = auth_client
    nginx_conf = tmp_path / "nginx.conf"
    nginx_conf.write_text(
        """
# 注释行应被忽略
http {
    server {
        listen 8095 ssl;
        server_name imported.a.com;
        ssl_certificate /etc/nginx/cert/a.pem;
        ssl_certificate_key /etc/nginx/cert/a.key;
        location / {
            proxy_pass http://127.0.0.1:9000/;
            proxy_set_header Host $host;
            proxy_read_timeout 60s;
        }
        location /static/ {
            root /var/www/static;
            index index.html;
        }
    }
    server {
        listen 8096;
        server_name imported.b.com;
        location /api/ {
            proxy_pass http://127.0.0.1:9001/;
        }
    }
}
""",
        encoding="utf-8",
    )

    result = client.post("/adminPage/server/importServer", data={"nginxPath": str(nginx_conf)}).json()
    assert result["success"] is True
    assert result["obj"] == "导入成功"

    page = client.post("/api/server/getPage", data={"current": 1, "limit": 10}).json()["obj"]
    assert page["count"] == 2
    names = {row["serverName"] for row in page["records"]}
    assert names == {"imported.a.com", "imported.b.com"}

    imported = next(row for row in page["records"] if row["serverName"] == "imported.a.com")
    assert imported["listen"] == "8095"
    assert imported["ssl"] == 1

    detail = client.post("/adminPage/server/detail", data={"id": imported["id"]}).json()["obj"]
    locations = {loc["path"]: loc for loc in detail["locationList"]}
    assert locations["/"]["type"] == 0
    assert locations["/"]["value"] == "http://127.0.0.1:9000/"
    assert locations["/static/"]["type"] == 1
    assert locations["/static/"]["rootType"] == "root"
    imported_params = json.loads(locations["/"]["locationParamJson"])
    pairs = {(item["name"], item["value"]) for item in imported_params}
    assert ("proxy_set_header", "Host $host") in pairs
    assert ("proxy_read_timeout", "60s") in pairs

    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "server_name imported.a.com;" in conf
    assert "proxy_pass http://127.0.0.1:9000/;" in conf
    assert "root /var/www/static;" in conf

    missing = client.post("/adminPage/server/importServer", data={"nginxPath": str(tmp_path / "none.conf")}).json()
    assert missing["success"] is False
    assert missing["msg"] == "目标文件不存在"


def test_config_params_crud(auth_client: TestClient) -> None:
    client = auth_client

    client.post(
        "/api/basic/insertOrUpdateBasic",
        data={"name": "worker_processes", "value": "auto"},
    )
    created = client.post(
        "/api/basic/insertOrUpdateBasic",
        data={"name": "worker_aio_requests", "value": "65535"},
    ).json()
    assert created["success"] is True
    assert created["obj"]["seq"] > 0

    rows = client.post("/api/basic/getBasic").json()["obj"]
    names = [row["name"] for row in rows]
    assert "worker_aio_requests" in names
    assert names[0] == "worker_processes"  # seq 升序

    basic_id = next(row["id"] for row in rows if row["name"] == "worker_aio_requests")
    assert client.post("/api/basic/delBasic", data={"id": basic_id}).json()["success"]
    names = [row["name"] for row in client.post("/api/basic/getBasic").json()["obj"]]
    assert "worker_aio_requests" not in names

    # 空内容被拒绝
    rejected = client.post("/api/basic/insertOrUpdateBasic", data={"name": "", "value": ""}).json()
    assert rejected["success"] is False
    assert rejected["msg"] == "参数内容为空"


def test_cert_file_upload_and_list(auth_client: TestClient) -> None:
    """证书目录的底层上传 / 列表接口（弹窗已改用压缩包，接口保留）。"""
    client = auth_client
    uploaded = client.post(
        "/adminPage/server/uploadCert",
        files={
            "file": (
                "demo.pem",
                b"-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n",
                "application/x-pem-file",
            )
        },
    ).json()
    assert uploaded["success"] is True
    path = uploaded["obj"]
    assert path.endswith(".pem")
    assert path.split("/")[-2] == "cert"

    listing = client.post("/adminPage/server/certFiles").json()
    assert listing["success"] is True
    assert any(item["path"] == path for item in listing["obj"])

    bad = client.post(
        "/adminPage/server/uploadCert",
        files={"file": ("evil.exe", b"MZ", "application/octet-stream")},
    ).json()
    assert bad["success"] is False
    assert "pem" in bad["msg"]


def test_server_user_auth(auth_client: TestClient) -> None:
    """用户认证：引用「用户名单」生成 auth_basic，账号不存在时报错。"""
    client = auth_client

    saved_user = client.post(
        "/api/password/insertOrUpdate",
        data={"name": "ops", "pass": "ops-pass", "descr": "运维入口"},
    ).json()
    assert saved_user["success"] is True
    users = client.post("/api/password/getList").json()["obj"]
    password_id = users[0]["id"]

    payload = _server_payload(serverName="auth.a.com", listen="8099", passwordId=password_id)
    locations = json.dumps([{"path": "/", "type": 0, "value": "http://127.0.0.1:9000/"}], ensure_ascii=False)
    saved = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(payload, ensure_ascii=False),
            "serverParamJson": "[]",
            "locationJson": locations,
        },
    ).json()
    assert saved["success"] is True

    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert 'auth_basic "运维入口";' in conf
    user_file = [line for line in conf.splitlines() if "auth_basic_user_file" in line]
    assert user_file and user_file[0].replace("\\", "/").endswith("/password/ops;")

    page = client.post("/api/server/getPage", data={"current": 1, "limit": 10, "keywords": "auth.a.com"}).json()["obj"]
    record = page["records"][0]
    detail = client.post("/adminPage/server/detail", data={"id": record["id"]}).json()["obj"]
    assert detail["server"]["passwordId"] == password_id

    # 引用不存在的账号
    missing = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps(_server_payload(serverName="auth.b.com", listen="8098", passwordId="missing"), ensure_ascii=False),
            "serverParamJson": "[]",
            "locationJson": locations,
        },
    ).json()
    assert missing["success"] is False
    assert "用户账号" in missing["msg"]

    # 关闭认证后不再生成 auth_basic
    saved = client.post(
        "/adminPage/server/addOver",
        data={
            "serverJson": json.dumps({**payload, "id": record["id"], "passwordId": ""}, ensure_ascii=False),
            "serverParamJson": "[]",
            "locationJson": locations,
        },
    ).json()
    assert saved["success"] is True
    conf = client.post("/adminPage/conf/loadConf").json()["obj"]["conf"]
    assert "auth_basic" not in conf
