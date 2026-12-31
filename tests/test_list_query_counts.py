"""列表页查询数回归：避免重新退化成按行 N+1。"""

from __future__ import annotations

from sqlalchemy import event

from app import dbops
from app import tables as T
from app.services import deny_allow, server, template, upstream


def _seed(database) -> None:  # noqa: ANN001
    with database.connect() as conn:
        for index in range(5):
            server_id = f"srv-{index}"
            dbops.insert_raw(
                conn,
                T.server,
                {
                    "id": server_id,
                    "server_name": f"site{index}.example.com",
                    "listen": str(8000 + index),
                    "proxy_type": "0",
                    "enable": "true",
                    "seq": str(index + 1),
                },
            )
            for loc_index in range(3):
                dbops.insert_raw(
                    conn,
                    T.location,
                    {
                        "id": f"loc-{index}-{loc_index}",
                        "server_id": server_id,
                        "path": f"/p{loc_index}/",
                        "type": "0",
                        "value": f"http://127.0.0.1:{9000 + loc_index}/",
                        "enable": "true",
                    },
                )
        for index in range(3):
            upstream_id = f"up-{index}"
            dbops.insert_raw(
                conn,
                T.upstream,
                {"id": upstream_id, "name": f"up{index}", "seq": str(index + 1), "enable": "true"},
            )
            for node_index in range(2):
                dbops.insert_raw(
                    conn,
                    T.upstream_server,
                    {
                        "id": f"node-{index}-{node_index}",
                        "upstream_id": upstream_id,
                        "server": f"10.0.0.{node_index + 1}",
                        "port": "8080",
                        "enable": "true",
                    },
                )
        for index in range(3):
            dbops.insert_raw(conn, T.template, {"id": f"tpl-{index}", "name": f"tpl{index}", "def": "server"})
        dbops.insert_raw(conn, T.deny_allow, {"id": "deny-1", "name": "黑名单", "ip": "203.0.113.0/24"})
        dbops.insert_raw(conn, T.server, {"id": "acl-srv", "server_name": "acl.example.com", "listen": "80", "deny_allow": "1", "deny_id": "deny-1"})


def _count_queries(database, fn):  # noqa: ANN001
    count = 0

    def before(*_args, **_kwargs):  # noqa: ANN002, ANN003
        nonlocal count
        count += 1

    event.listen(database.engine, "before_cursor_execute", before)
    try:
        with database.connect() as conn:
            result = fn(conn)
    finally:
        event.remove(database.engine, "before_cursor_execute", before)
    return result, count


def test_server_page_queries_are_batched(database) -> None:  # noqa: ANN001
    _seed(database)
    result, count = _count_queries(database, lambda conn: server.page(conn, 1, 10, "", "all"))
    assert len(result["records"]) == 6
    assert count <= 4
    first = next(item for item in result["records"] if item["serverName"] == "site0.example.com")
    assert len(first["targetItems"]) == 3


def test_upstream_page_queries_are_batched(database) -> None:  # noqa: ANN001
    _seed(database)
    result, count = _count_queries(database, lambda conn: upstream.page(conn, 1, 10, ""))
    assert len(result["records"]) == 3
    assert count <= 3
    assert all(len(item["nodeItems"]) == 2 for item in result["records"])


def test_deny_and_template_lists_are_batched(database) -> None:  # noqa: ANN001
    _seed(database)
    remains, count = _count_queries(database, deny_allow.list_all)
    assert count <= 4
    assert remains[0]["usage"] == 1

    templates, count = _count_queries(database, template.list_all)
    assert count <= 3
    assert len(templates) == 3
