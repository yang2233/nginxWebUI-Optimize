"""极简数据访问层。

Java 版用自研 ORM + 条件构造器；这里只保留配置生成与 CRUD 需要的查询，
返回普通 ``dict``，列名即数据库列名（snake_case），由 API 层统一转 camelCase。

排序规则刻意与 Java 版保持一致，否则金样本会逐字不一致：
- ``basic`` / ``http``：``seq ASC``
- ``server`` / ``upstream``：``seq DESC``
- ``location`` / ``param`` / ``upstream_server``：按 id 数值倒序（等价 Java 的自然顺序）

id / seq 都是 TEXT，排序前必须 CAST；这里用 SQLAlchemy 的 ``cast(..., Integer)``，
由方言自己生成 ``CAST(... AS INTEGER)``（SQLite）或 ``CAST(... AS SIGNED INTEGER)``（MySQL），
避免把 SQLite 专用写法带到远程 MySQL。
"""

from __future__ import annotations

from typing import Any, Sequence

from sqlalchemy import Integer, asc, cast, desc, literal_column, select
from sqlalchemy.engine import Connection
from sqlalchemy.sql.elements import ColumnElement

from . import tables as T

Row = dict[str, Any]


class Repo:
    def __init__(self, conn: Connection):
        self.conn = conn
        self._prefetched = False
        self._params_by: dict[str, dict[str, list[Row]]] = {}
        self._params_by_template: dict[str, list[Row]] = {}
        self._locations_by_server: dict[str, list[Row]] = {}
        self._upstream_servers_by_upstream: dict[str, list[Row]] = {}
        self._templates: list[Row] = []
        self._settings: dict[str, str | None] = {}
        self._by_id: dict[str, dict[str, Row]] = {}

    # ------------------------------------------------------------ 构建期缓存
    def prefetch(self) -> None:
        """一次性预取配置生成需要的表，避免按 server/location 逐条查询。

        只影响 ``build_conf`` 这类整份配置生成；CRUD 页面仍走普通查询，
        所以不会把写操作后的旧数据缓存起来。
        """
        if self._prefetched:
            return
        self._prefetched = True

        params = self.all(T.param)
        by_column: dict[str, dict[str, list[Row]]] = {
            "server": {},
            "location": {},
            "upstream": {},
            "template": {},
        }
        for row in params:
            for column in ("server_id", "location_id", "upstream_id", "template_id"):
                value = str(row.get(column) or "")
                if not value:
                    continue
                key = column.removesuffix("_id")
                by_column[key].setdefault(value, []).append(row)
        self._params_by = by_column
        self._params_by_template = by_column["template"]

        locations = self.all(T.location)
        for row in locations:
            value = str(row.get("server_id") or "")
            if value:
                self._locations_by_server.setdefault(value, []).append(row)

        nodes = self.all(T.upstream_server)
        for row in nodes:
            value = str(row.get("upstream_id") or "")
            if value:
                self._upstream_servers_by_upstream.setdefault(value, []).append(row)

        self._templates = self.all(T.template)
        self._settings = {}
        for row in self.all(T.setting):
            # 与 first() 一致：重复 key 取 id 最大的一条
            self._settings.setdefault(str(row.get("key")), row.get("value"))
        for table in (T.server, T.upstream, T.password, T.deny_allow):
            self._by_id[table.name] = {
                str(row.get("id")): row for row in self.all(table)
            }

    # ------------------------------------------------------------------ 基础
    @staticmethod
    def _order(table, order_by: str | None, descending: bool) -> ColumnElement | None:
        if order_by is None:
            # Java SqlHelper：没有显式 Sort 时统一按雪花 id 数值倒序
            # （最新插入的在最前）。少了这一条，location/param 的顺序会与 Java 版相反。
            return cast(table.c.id, Integer).desc()
        if order_by == "seq":
            # seq 在 SQLite 里是 TEXT，直接排序会得到 1,10,2 这种字典序；
            # Java 版的 seq 是数值，必须 CAST 后比较。
            column = cast(table.c.seq, Integer)
        else:
            column = table.c[order_by] if order_by in table.c else literal_column(order_by)
        return desc(column) if descending else asc(column)

    def all(self, table, *, order_by: str | None = None, descending: bool = False) -> list[Row]:
        stmt = select(table)
        order = self._order(table, order_by, descending)
        if order is not None:
            stmt = stmt.order_by(order)
        return [dict(row) for row in self.conn.execute(stmt).mappings()]

    def where(
        self,
        table,
        clause: ColumnElement,
        *,
        order_by: str | None = None,
        descending: bool = False,
    ) -> list[Row]:
        stmt = select(table).where(clause)
        order = self._order(table, order_by, descending)
        if order is not None:
            stmt = stmt.order_by(order)
        return [dict(row) for row in self.conn.execute(stmt).mappings()]

    def first(self, table, clause: ColumnElement) -> Row | None:
        stmt = select(table).where(clause).order_by(cast(table.c.id, Integer).desc()).limit(1)
        row = self.conn.execute(stmt).mappings().first()
        return dict(row) if row is not None else None

    def by_id(self, table, id_: str | None) -> Row | None:
        if not id_:
            return None
        if self._prefetched and table.name in self._by_id:
            return self._by_id[table.name].get(str(id_))
        return self.first(table, table.c.id == id_)

    # ------------------------------------------------------------------ 配置
    def setting(self, key: str) -> str | None:
        if self._prefetched:
            return self._settings.get(key)
        row = self.first(T.setting, T.setting.c.key == key)
        return row["value"] if row is not None else None

    def is_decompose(self) -> bool:
        return self.setting("decompose") == "true"

    def basic_list(self) -> list[Row]:
        return self.all(T.basic, order_by="seq")

    def http_list(self) -> list[Row]:
        return self.all(T.http, order_by="seq")

    def stream_list(self) -> list[Row]:
        return self.all(T.stream, order_by="seq")

    def servers_by_proxy_types(self, proxy_types: Sequence[str]) -> list[Row]:
        return self.where(
            T.server,
            T.server.c.proxy_type.in_(list(proxy_types)),
            order_by="seq",
            descending=True,
        )

    def forwards(self) -> list[Row]:
        """正向代理：按 seq 倒序，新配置排在前面。"""
        return self.all(T.forward, order_by="seq", descending=True)

    def upstreams_by_proxy_type(self, proxy_type: int) -> list[Row]:
        return self.where(
            T.upstream,
            T.upstream.c.proxy_type == str(proxy_type),
            order_by="seq",
            descending=True,
        )

    def upstream_servers(self, upstream_id: str) -> list[Row]:
        if self._prefetched:
            return self._upstream_servers_by_upstream.get(str(upstream_id), [])
        return self.where(T.upstream_server, T.upstream_server.c.upstream_id == upstream_id)

    def locations(self, server_id: str) -> list[Row]:
        if self._prefetched:
            return self._locations_by_server.get(str(server_id), [])
        return self.where(T.location, T.location.c.server_id == server_id)

    def templates_for(self, type_: str) -> list[Row]:
        if self._prefetched:
            return [row for row in self._templates if str(row.get("def")) == type_]
        return self.where(T.template, T.template.c["def"] == type_)

    def params_for(self, type_id: str, type_: str) -> list[Row]:
        """返回对象上的参数。

        server / location 的模板参数通过 ``template_value`` 显式挂到对象上
        （编辑弹窗里选择，或新建时由默认模板自动带入），不再按 ``template.def``
        全量自动展开，否则「默认模板 + 手动选择」会生成两份相同指令。
        upstream 页暂时没有模板选择控件，仍按 def=upstream 的模板自动应用。
        """
        if self._prefetched:
            rows: list[Row] = []
            if type_ == "upstream":
                for template in self.templates_for("upstream"):
                    rows.extend(self._params_by_template.get(str(template["id"]), []))

            column = "server" if "server" in type_ else type_
            if column in self._params_by:
                rows.extend(self._params_by[column].get(str(type_id), []))
            return rows

        rows: list[Row] = []
        if type_ == "upstream":
            for template in self.templates_for("upstream"):
                rows.extend(self.where(T.param, T.param.c.template_id == template["id"]))

        column = "server" if "server" in type_ else type_
        if column in {"server", "location", "upstream", "template"}:
            rows.extend(self.where(T.param, T.param.c[f"{column}_id"] == type_id))
        return rows

    def template_params(self, template_id: str) -> list[Row]:
        if self._prefetched:
            return self._params_by_template.get(str(template_id), [])
        return self.where(T.param, T.param.c.template_id == template_id)
