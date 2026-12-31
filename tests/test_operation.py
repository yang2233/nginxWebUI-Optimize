"""操作记录：写入、查询、权限与 30 天保留。"""

from __future__ import annotations

from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from app import dbops
from app import tables as T
from app.services import operation as operation_service


def test_operation_classifies_batch_cert_action() -> None:
    assert operation_service.classify("/adminPage/server/batchCert") == (
        "反向代理",
        "批量设置证书",
    )
    assert operation_service.should_record("/adminPage/server/batchCert") is True


def test_operation_log_records_state_change(auth_client: TestClient) -> None:
    client = auth_client

    saved = client.post(
        "/adminPage/template/addOver",
        data={"name": "日志测试模板", "def": "server", "paramJson": "[]"},
    ).json()
    assert saved["success"] is True

    page = client.post(
        "/adminPage/operation/getPage",
        data={"curr": 1, "limit": 30, "keywords": "admin"},
    ).json()
    assert page["success"] is True
    records = page["obj"]["records"]
    assert any(
        item.get("adminName") == "admin"
        and item.get("module") == "参数模板"
        and item.get("action") == "保存"
        and item.get("result") == "成功"
        for item in records
    )

    # 只读接口（如健康检查）不应产生新记录
    before = page["obj"]["count"]
    client.get("/adminPage/about/health")
    after = client.post(
        "/adminPage/operation/getPage", data={"curr": 1, "limit": 30}
    ).json()["obj"]["count"]
    assert after == before


def test_operation_log_retention_30_days(auth_client: TestClient) -> None:
    client = auth_client
    db = client.app.state.db
    old_time = (datetime.now() - timedelta(days=31)).strftime("%Y-%m-%d %H:%M:%S")
    with db.connect() as conn:
        dbops.insert_row(
            conn,
            T.operation_log,
            {
                "time": old_time,
                "admin_id": "x",
                "admin_name": "old",
                "module": "反向代理",
                "action": "删除",
                "result": "成功",
            },
        )

    page = client.post(
        "/adminPage/operation/getPage", data={"curr": 1, "limit": 100}
    ).json()
    assert page["success"] is True
    assert all(item.get("time") != old_time for item in page["obj"]["records"])


def test_operation_log_requires_login(auth_client: TestClient) -> None:
    client = auth_client
    client.post("/adminPage/login/loginOut")
    denied = client.post("/adminPage/operation/getPage", data={"curr": 1, "limit": 10}).json()
    assert denied["success"] is False
    assert denied["status"] == "401"
