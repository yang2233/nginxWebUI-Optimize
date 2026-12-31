from __future__ import annotations

import base64

from fastapi.testclient import TestClient

from app import captcha as captcha_module


def twice(value: str) -> str:
    return base64.b64encode(base64.b64encode(value.encode("utf-8"))).decode("ascii")


def _login_payload(code: str, captcha_id: str) -> dict:
    return {
        "name": twice("admin"),
        "pass": twice("Admin123456"),
        "code": twice(code),
        "captchaId": captcha_id,
    }


def test_captcha_id_login_flow(client: TestClient, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(captcha_module, "new_code", lambda: "A2B3C")

    image = client.get("/adminPage/login/getCode?t=unit-test-1")
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert image.content.startswith(b"\x89PNG")

    result = client.post(
        "/adminPage/login/login", data=_login_payload("a2b3c", "unit-test-1")
    ).json()
    assert result["success"] is True


def test_captcha_is_single_use_and_id_bound(client: TestClient, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(captcha_module, "new_code", lambda: "A2B3C")
    client.get("/adminPage/login/getCode?t=unit-test-2")

    # 用错 id：即使验证码字符正确也应失败
    wrong_id = client.post(
        "/adminPage/login/login", data=_login_payload("a2b3c", "another-id")
    ).json()
    assert wrong_id["success"] is False
    assert "验证码" in wrong_id["msg"]

    # 正确 id 登录成功后，同一个验证码不能再次使用
    first = client.post(
        "/adminPage/login/login", data=_login_payload("a2b3c", "unit-test-2")
    ).json()
    assert first["success"] is True
    second = client.post(
        "/adminPage/login/login", data=_login_payload("a2b3c", "unit-test-2")
    ).json()
    assert second["success"] is False
