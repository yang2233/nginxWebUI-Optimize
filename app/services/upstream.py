"""负载均衡服务，移植 ``UpstreamService``。"""

from __future__ import annotations

from sqlalchemy import Integer, and_, cast, func, or_, select
from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..ids import next_id
from ..jsonutil import to_dict
from ..repo import Repo
from ..serialize import row_to_json
from . import params as params_service

MSG_SAME_NAME = "与已有负载均衡重名"


class DuplicateName(Exception):
    pass


def page(
    conn: Connection,
    curr: int,
    limit: int,
    keywords: str | None,
    proxy_type: str | None = None,
) -> dict:
    clause = None
    if keywords:
        text = f"%{keywords.strip()}%"
        clause = or_(T.upstream.c.name.like(text), T.upstream.c.descr.like(text))

    count_stmt = select(func.count()).select_from(T.upstream)
    rows_stmt = select(T.upstream).order_by(T.upstream.c.seq.desc()).limit(limit).offset((curr - 1) * limit)
    if clause is not None:
        count_stmt = count_stmt.where(clause)
        rows_stmt = rows_stmt.where(clause)

    proxy_types = [part.strip() for part in str(proxy_type or "").split(",") if part.strip()]
    if proxy_types:
        proxy_clause = T.upstream.c.proxy_type.in_(proxy_types)
        count_stmt = count_stmt.where(proxy_clause)
        rows_stmt = rows_stmt.where(proxy_clause)

    total = conn.execute(count_stmt).scalar_one()
    rows = [dict(row) for row in conn.execute(rows_stmt).mappings()]
    nodes_by_upstream = _nodes_by_upstream(conn, [str(row["id"]) for row in rows])
    records = []
    for row in rows:
        item = row_to_json("upstream", row)
        item["nodeItems"] = [
            row_to_json("upstream_server", node)
            for node in nodes_by_upstream.get(str(row["id"]), [])
        ]
        records.append(item)
    return {
        "count": total,
        "curr": curr,
        "limit": limit,
        "records": records,
    }


def _nodes_by_upstream(conn: Connection, upstream_ids: list[str]) -> dict[str, list[dict]]:
    """列表页一次取完当前页的节点，避免每个上游组查一次。"""
    if not upstream_ids:
        return {}
    stmt = (
        select(T.upstream_server)
        .where(T.upstream_server.c.upstream_id.in_(upstream_ids))
        .order_by(cast(T.upstream_server.c.id, Integer).desc())
    )
    grouped: dict[str, list[dict]] = {}
    for row in conn.execute(stmt).mappings():
        item = dict(row)
        grouped.setdefault(str(item.get("upstream_id")), []).append(item)
    return grouped


def detail(conn: Connection, id_: str) -> dict | None:
    repo = Repo(conn)
    upstream = repo.by_id(T.upstream, id_)
    if upstream is None:
        return None

    servers = repo.upstream_servers(id_)
    return {
        "upstream": row_to_json("upstream", upstream),
        "upstreamServerList": [row_to_json("upstream_server", row) for row in servers],
        "paramJson": params_service.params_json(conn, "upstream_id", id_),
    }


def _count_by_name(conn: Connection, name: str, exclude_id: str | None = None) -> int:
    clause = T.upstream.c.name == name
    if exclude_id:
        clause = and_(clause, T.upstream.c.id != exclude_id)
    return conn.execute(select(func.count()).select_from(T.upstream).where(clause)).scalar_one()


def save(
    conn: Connection,
    upstream: dict,
    upstream_server_json: str | None,
    upstream_param_json: str | None,
) -> str:
    data = to_dict(upstream)
    is_new = not data.get("id")
    if is_new:
        data["seq"] = next_id()

    if _count_by_name(conn, str(data.get("name") or ""), None if is_new else str(data.get("id"))) > 0:
        raise DuplicateName(MSG_SAME_NAME)

    try:
        proxy_type = int(str(data.get("proxy_type") or 0))
    except (TypeError, ValueError) as exc:
        raise ValueError("代理类型不正确") from exc
    if proxy_type not in {0, 1}:
        raise ValueError("代理类型不正确")
    data["proxy_type"] = str(proxy_type)
    if proxy_type == 1 or data.get("tactics") is None:
        data["tactics"] = ""

    upstream_id = dbops.insert_or_update(conn, T.upstream, data)

    dbops.delete_where(conn, T.param, T.param.c.upstream_id == upstream_id)
    params_service.replace_params(
        conn,
        params_service.load_list(upstream_param_json),
        "upstream_id",
        upstream_id,
    )

    servers = _load_servers(upstream_server_json)
    _validate_servers(servers)
    has_primary = any(
        str(node.get("enable") or "").strip().lower() in {"1", "true", "yes", "on"}
        and str(node.get("status") or "none").strip() != "backup"
        for node in servers
    )
    if not has_primary:
        raise ValueError("负载均衡至少需要一个启用且非备用（backup）的节点")
    tactics = str(data.get("tactics") or "").strip().lower()
    if proxy_type == 0 and (tactics == "ip_hash" or tactics.startswith("hash")):
        if any(str(node.get("status") or "").strip() == "backup" for node in servers):
            raise ValueError(
                f"{tactics} 策略不支持备用节点 backup，请改用轮询或 least_conn，或将节点状态改为正常"
            )
    dbops.delete_where(conn, T.upstream_server, T.upstream_server.c.upstream_id == upstream_id)
    for node in servers:
        node["upstream_id"] = upstream_id
        dbops.insert_row(conn, T.upstream_server, node)

    return upstream_id


MAX_MAX_CONNS = 2_147_483_647


def _validate_servers(servers: list[dict]) -> None:
    for node in servers:
        raw = node.get("max_conns")
        if raw is None or str(raw).strip() == "":
            continue
        try:
            value = int(str(raw).strip())
        except (TypeError, ValueError) as exc:
            raise ValueError("最大连接 max_conns 必须是整数") from exc
        if value < 0 or value > MAX_MAX_CONNS:
            raise ValueError(f"最大连接 max_conns 不能超过 {MAX_MAX_CONNS}")


def _load_servers(text: str | None) -> list[dict]:
    from ..jsonutil import loads

    raw = loads(text, [])
    if not isinstance(raw, list):
        return []
    result = []
    for item in raw:
        if isinstance(item, dict):
            data = to_dict(item)
            data.pop("id", None)
            result.append(data)
    return list(reversed(result))


def delete(conn: Connection, id_: str) -> None:
    for single in str(id_).split(","):
        if not single:
            continue
        dbops.delete_where(conn, T.upstream, T.upstream.c.id == single)
        dbops.delete_where(conn, T.upstream_server, T.upstream_server.c.upstream_id == single)


def set_enable(conn: Connection, id_: str, enable: bool) -> None:
    dbops.update_row(conn, T.upstream, id_, {"enable": "true" if enable else "false"})


# ---------------------------------------------------------------- 预览
def preview(
    conn: Connection,
    upstream: dict,
    upstream_server_json: str | None,
    upstream_param_json: str | None,
) -> dict:
    """生成未保存负载均衡的配置预览（用于编辑弹窗里的实时预览），不写库、不落地。"""
    from ..nginx.builder import ConfBuilder

    repo = Repo(conn)
    row = _preview_row(T.upstream, to_dict(upstream), "preview-upstream")
    if not str(row.get("name") or "").strip():
        row["name"] = "upstream_name"
    try:
        proxy_type = int(str(row.get("proxy_type") or 0))
    except (TypeError, ValueError):
        proxy_type = 0
    if proxy_type not in {0, 1}:
        proxy_type = 0
    row["proxy_type"] = str(proxy_type)
    # 与 save 一致：TCP/UDP 型不使用策略
    if proxy_type == 1:
        row["tactics"] = ""

    nodes: list[dict] = []
    # 注意：这里不反转。前端数组顺序即生成顺序（save 反转插入 + 按 id 倒序读取后等价）
    for index, node in enumerate(params_service.load_list(upstream_server_json)):
        node_row = _preview_row(T.upstream_server, node, f"preview-node-{index}")
        if not str(node_row.get("status") or "").strip():
            node_row["status"] = "none"
        # 空串按未填写处理，避免生成 weight= / param 尾随空格等脏数据
        for key in ("port", "weight", "fail_timeout", "max_fails", "max_conns", "param"):
            if node_row.get(key) is not None and str(node_row[key]).strip() == "":
                node_row[key] = None
        # 地址/端口不全的节点跳过（保存时由表单校验拦截）
        if not str(node_row.get("server") or "").strip() or node_row.get("port") is None:
            continue
        nodes.append(node_row)

    # def=upstream 的模板参数会自动展开进最终配置，预览必须一并带上
    params = repo.params_for("preview-upstream", "upstream")
    params.extend(_preview_params(upstream_param_json, "preview-up"))

    return ConfBuilder(repo).build_upstream_preview(
        row,
        nodes,
        params,
        decompose=repo.is_decompose(),
    )


def _preview_row(table, data: dict, id_: str) -> dict:  # noqa: ANN001
    row: dict = {key: None for key in table.c.keys()}
    for key, value in data.items():
        if key in row:
            row[key] = value
    for key, value in T.DEFAULTS.get(table.name, {}).items():
        if row.get(key) is None:
            row[key] = value
    row["id"] = id_
    return row


def _preview_params(raw_json: str | None, prefix: str) -> list[dict]:
    from ..jsonutil import loads

    raw = loads(raw_json, [])
    if not isinstance(raw, list):
        return []
    rows = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            continue
        data = to_dict(item)
        row = _preview_row(T.param, data, f"{prefix}-{index}")
        row["name"] = data.get("name") or ""
        row["value"] = data.get("value") or ""
        rows.append(row)
    return rows
