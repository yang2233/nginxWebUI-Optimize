"""参数模板服务，移植 ``TemplateService``。"""

from __future__ import annotations

from sqlalchemy import and_, func, select
from sqlalchemy.engine import Connection

from .. import dbops
from .. import tables as T
from ..jsonutil import dumps, loads, to_dict
from ..repo import Repo
from ..serialize import row_to_json, rows_to_json
from . import settings as settings_service

MSG_SAME_NAME = "与已有模板重名"
DEFAULT_SERVER_KEY = "templateDefaultServer"
DEFAULT_LOCATION_KEY = "templateDefaultLocation"


class DuplicateName(Exception):
    pass


def _default_ids(conn: Connection, key: str) -> list[str]:
    raw = loads(settings_service.get(conn, key), [])
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw if item]


def _save_default_ids(conn: Connection, key: str, ids: list[str]) -> None:
    settings_service.set_value(conn, key, dumps(ids))


def _set_default(conn: Connection, template_id: str, def_: str, is_default: bool) -> None:
    """按模板的适用位置，把它加入/移出 server 或 location 的默认列表。"""
    server_ids = [item for item in _default_ids(conn, DEFAULT_SERVER_KEY) if item != template_id]
    location_ids = [item for item in _default_ids(conn, DEFAULT_LOCATION_KEY) if item != template_id]

    if is_default:
        if def_ == "server":
            server_ids.append(template_id)
        elif def_ == "location":
            location_ids.append(template_id)

    _save_default_ids(conn, DEFAULT_SERVER_KEY, server_ids)
    _save_default_ids(conn, DEFAULT_LOCATION_KEY, location_ids)


def _with_defaults(conn: Connection, item: dict) -> dict:
    item["defaultServer"] = str(item.get("id")) in _default_ids(conn, DEFAULT_SERVER_KEY)
    item["defaultLocation"] = str(item.get("id")) in _default_ids(conn, DEFAULT_LOCATION_KEY)
    return item


def list_all(conn: Connection) -> list[dict]:
    rows = Repo(conn).all(T.template)
    server_defaults = set(_default_ids(conn, DEFAULT_SERVER_KEY))
    location_defaults = set(_default_ids(conn, DEFAULT_LOCATION_KEY))
    items = []
    for row in rows:
        item = row_to_json("template", row)
        template_id = str(item.get("id"))
        item["defaultServer"] = template_id in server_defaults
        item["defaultLocation"] = template_id in location_defaults
        items.append(item)
    return items


def _count_by_name(conn: Connection, name: str, exclude_id: str | None = None) -> int:
    clause = T.template.c.name == name
    if exclude_id:
        clause = and_(clause, T.template.c.id != exclude_id)
    return conn.execute(select(func.count()).select_from(T.template).where(clause)).scalar_one()


def save(conn: Connection, template: dict, param_json: str | None) -> str:
    from .params import load_list, replace_params

    data = to_dict(template)
    is_default = str(data.pop("is_default", "")).strip().lower() in {"1", "true"}
    is_new = not data.get("id")
    if _count_by_name(conn, str(data.get("name") or ""), None if is_new else str(data.get("id"))) > 0:
        raise DuplicateName(MSG_SAME_NAME)

    template_id = dbops.insert_or_update(conn, T.template, data)

    dbops.delete_where(conn, T.param, T.param.c.template_id == template_id)
    replace_params(conn, load_list(param_json), "template_id", template_id)
    _set_default(conn, template_id, str(data.get("def") or ""), is_default)
    return template_id


def set_default(conn: Connection, id_: str, is_default: bool) -> None:
    """只切换默认标记，不重写模板参数。"""
    template = Repo(conn).by_id(T.template, id_)
    if template is None:
        raise ValueError("模板不存在")
    _set_default(conn, id_, str(template.get("def") or ""), is_default)


def detail(conn: Connection, id_: str) -> dict | None:
    template = Repo(conn).by_id(T.template, id_)
    if template is None:
        return None
    params = Repo(conn).template_params(id_)
    return {
        "template": _with_defaults(conn, row_to_json("template", template)),
        "count": len(params),
        "paramList": rows_to_json("param", params),
    }


def defaults(conn: Connection) -> dict:
    """新建反向代理时自动带上的参数模板（含模板内参数）。"""
    result: dict[str, list[dict]] = {"server": [], "location": []}
    for key, target in ((DEFAULT_SERVER_KEY, "server"), (DEFAULT_LOCATION_KEY, "location")):
        for template_id in _default_ids(conn, key):
            template = Repo(conn).by_id(T.template, template_id)
            if template is None:
                continue
            params = Repo(conn).template_params(template_id)
            result[target].append(
                {
                    "id": template_id,
                    "name": str(template.get("name") or ""),
                    "def": template.get("def") or "",
                    "paramList": rows_to_json("param", params),
                }
            )
    return result


def delete(conn: Connection, id_: str) -> None:
    ids = [item for item in str(id_).split(",") if item]
    if not ids:
        return
    dbops.delete_where(conn, T.template, T.template.c.id.in_(ids))
    dbops.delete_where(conn, T.param, T.param.c.template_id.in_(ids))
    dbops.delete_where(conn, T.param, T.param.c.template_value.in_(ids))
    _save_default_ids(
        conn,
        DEFAULT_SERVER_KEY,
        [item for item in _default_ids(conn, DEFAULT_SERVER_KEY) if item not in ids],
    )
    _save_default_ids(
        conn,
        DEFAULT_LOCATION_KEY,
        [item for item in _default_ids(conn, DEFAULT_LOCATION_KEY) if item not in ids],
    )
