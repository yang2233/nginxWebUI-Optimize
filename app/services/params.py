"""参数（Param）读写，对应 Java ``ParamService`` 里与配置生成无关的部分。"""

from __future__ import annotations

from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..jsonutil import dumps, loads, to_dict
from ..repo import Repo
from ..serialize import row_to_json


def load_list(text: str | None) -> list[dict]:
    """解析前端传来的参数数组 JSON；丢弃 id，插入时一律重新生成。"""
    raw = loads(text, [])
    if not isinstance(raw, list):
        return []
    result = []
    for item in raw:
        if isinstance(item, dict):
            data = to_dict(item)
            data.pop("id", None)
            result.append(data)
    return result


def direct_params(conn: Connection, column: str, id_: str) -> list[dict]:
    """只取直接挂在对象上的参数（不含模板默认参数）。"""
    return Repo(conn).where(T.param, T.param.c[column] == id_)


def params_json(conn: Connection, column: str, id_: str) -> str:
    """等价 ``ParamService.getJsonByTypeId``：返回参数数组的 JSON 字符串。"""
    repo = Repo(conn)
    items = []
    for row in direct_params(conn, column, id_):
        extra = {}
        if row.get("template_value"):
            template = repo.by_id(T.template, row["template_value"])
            if template is not None:
                extra["templateName"] = template["name"]
        items.append(row_to_json("param", row, extra=extra))
    return dumps(items)


def replace_params(
    conn: Connection,
    rows: list[dict],
    column: str,
    id_: str,
    *,
    reverse: bool = True,
) -> None:
    """整体替换某对象下的参数；插入前反转，保证列表顺序与输入一致。"""
    ordered = list(reversed(rows)) if reverse else list(rows)
    for row in ordered:
        data = dict(row)
        data.pop("id", None)
        data[column] = id_
        dbops.insert_row(conn, T.param, data)
