"""单管理员模式：只允许 admin 登录，用户管理接口已移除。"""

from __future__ import annotations

import base64

from fastapi.testclient import TestClient

from app import dbops
from app import tables as T
from app.bootstrap import encode_pass


def _twice(value: str) -> str:
    return base64.b64encode(base64.b64encode(value.encode("utf-8"))).decode("ascii")


def _login(client: TestClient, name: str, password: str) -> dict:
    client.post("/adminPage/login/loginOut")
    client.get("/adminPage/login/getCode")
    return client.post(
        "/adminPage/login/login",
        data={"name": _twice(name), "pass": _twice(password), "code": _twice("1111")},
    ).json()


def test_only_admin_can_login(auth_client: TestClient) -> None:
    client = auth_client
    # 即使数据库里残留其它账号，登录入口也只接受 admin
    with client.app.state.db.connect() as conn:
        dbops.insert_row(
            conn,
            T.admin,
            {"name": "ops", "pass": encode_pass("Ops123456"), "auth": "false", "api": "false", "type": "1"},
        )

    assert _login(client, "ops", "Ops123456")["success"] is False
    assert _login(client, "admin", "Admin123456")["success"] is True


def test_admin_management_endpoints_removed(auth_client: TestClient) -> None:
    client = auth_client
    for path, data in (
        ("/adminPage/admin/getPage", {"curr": 1, "limit": 10}),
        ("/adminPage/admin/detail", {"id": "x"}),
        ("/adminPage/admin/addOver", {"name": "ops", "pass": "Ops123456", "type": 1}),
        ("/adminPage/admin/del", {"id": "x"}),
    ):
        assert client.post(path, data=data).status_code == 404, path

    # 改密接口仍保留
    response = client.post(
        "/adminPage/admin/changePassword",
        data={"oldPass": "bad-pass", "newPass": "NewPass123"},
    )
    assert response.status_code == 200
    assert response.json()["success"] is False
