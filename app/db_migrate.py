"""SQLite -> MySQL 数据迁移。

保留源库的主键、create_time/update_time 和所有业务字段，适合把现有
``data/sqlite.db`` 整体搬到 MySQL。目标库默认必须是空库；确认后可以加
``--truncate`` 清空目标库再导入。

用法示例（密码建议放环境变量，避免出现在命令历史里）::

    $env:NGINXWEBUI_DB_URL='mysql+pymysql://user:pass@host:3306/nginxwebui?charset=utf8mb4'
    python -m app.db_migrate --source ./data/sqlite.db --truncate

先预览不写入::

    python -m app.db_migrate --source ./data/sqlite.db --dry-run
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Callable, Iterable

from sqlalchemy import MetaData, create_engine, delete, func, insert, inspect, select
from sqlalchemy.engine import Engine

from . import tables as T
from .db import Database

Logger = Callable[[str], None]


def _source_engine(value: str) -> Engine:
    if "://" in value:
        return create_engine(value, future=True)
    path = Path(value).expanduser().resolve()
    return create_engine(f"sqlite:///{path.as_posix()}", future=True)


def _target_url(value: str | None) -> str:
    url = value or os.environ.get("NGINXWEBUI_DB_URL") or os.environ.get("NGINXWEBUI_DATABASE_URL")
    if not url:
        raise SystemExit("缺少目标库连接串：请传 --target-url，或设置 NGINXWEBUI_DB_URL")
    return url


def copy_database(
    source_engine: Engine,
    target: Database,
    *,
    truncate: bool = False,
    dry_run: bool = False,
    batch_size: int = 500,
    log: Logger = print,
) -> dict[str, int]:
    """把 source_engine 的全部业务表复制到 target（保留 id）。

    目标库非空且没传 ``truncate=True`` 时直接拒绝，避免误覆盖。
    """
    source_meta = MetaData()
    source_meta.reflect(bind=source_engine)
    tables = list(T.metadata.sorted_tables)

    if dry_run:
        target_tables: set[str] = set(inspect(target.engine).get_table_names())
    else:
        target.init_schema()
        target_tables = {table.name for table in tables}

    with source_engine.connect() as source_conn, target.connect() as target_conn:
        target_counts = {
            table.name: (
                target_conn.execute(select(func.count()).select_from(table)).scalar_one()
                if table.name in target_tables
                else 0
            )
            for table in tables
        }
        non_empty = {name: count for name, count in target_counts.items() if count}
        if non_empty and not truncate and not dry_run:
            detail = ", ".join(f"{name}={count}" for name, count in sorted(non_empty.items()))
            raise RuntimeError(f"目标库已有数据（{detail}）；确认覆盖请加 --truncate")

        plan: dict[str, int] = {}
        for table in tables:
            source_table = source_meta.tables.get(table.name)
            if source_table is None:
                plan[table.name] = 0
                continue
            columns = [column.name for column in table.columns if column.name in source_table.c]
            if "id" not in columns:
                raise RuntimeError(f"源表 {table.name} 缺少主键 id")
            if not columns:
                plan[table.name] = 0
                continue
            stmt = select(*(source_table.c[name] for name in columns))
            plan[table.name] = source_conn.execute(
                select(func.count()).select_from(source_table)
            ).scalar_one()

        if dry_run:
            log("dry-run：目标库将写入以下行数")
            for name, count in plan.items():
                if count or target_counts.get(name):
                    log(f"  {name}: 目标现有 {target_counts.get(name, 0)} -> 导入 {count}")
            return plan

        if truncate:
            for table in reversed(tables):
                target_conn.execute(delete(table))

        for table in tables:
            count = plan.get(table.name, 0)
            if not count:
                continue
            source_table = source_meta.tables[table.name]
            columns = [column.name for column in table.columns if column.name in source_table.c]
            stmt = select(*(source_table.c[name] for name in columns))
            rows: list[dict] = []
            result = source_conn.execute(stmt).mappings()
            for row in result:
                rows.append(dict(row))
                if len(rows) >= batch_size:
                    target_conn.execute(insert(table), rows)
                    rows.clear()
            if rows:
                target_conn.execute(insert(table), rows)
            log(f"  {table.name}: {count}")

    return plan


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SQLite -> MySQL 数据迁移（保留主键和业务数据）")
    parser.add_argument("--source", default="data/sqlite.db", help="源 SQLite 文件或 SQLAlchemy URL")
    parser.add_argument("--target-url", default=None, help="目标 SQLAlchemy URL；默认读 NGINXWEBUI_DB_URL")
    parser.add_argument("--truncate", action="store_true", help="清空目标库后导入（危险，需确认）")
    parser.add_argument("--dry-run", action="store_true", help="只统计，不写入")
    parser.add_argument("--batch-size", type=int, default=500, help="每批写入行数")
    args = parser.parse_args(list(argv) if argv is not None else None)

    source_engine = _source_engine(args.source)
    target = Database(_target_url(args.target_url))
    try:
        print(f"源库: {source_engine.url}")
        print(f"目标库: {target.label}")
        counts = copy_database(
            source_engine,
            target,
            truncate=args.truncate,
            dry_run=args.dry_run,
            batch_size=max(1, args.batch_size),
        )
        if not args.dry_run:
            total = sum(counts.values())
            print(f"迁移完成：{sum(1 for n in counts.values() if n)} 张有数据的表，共 {total} 行")
        return 0
    finally:
        source_engine.dispose()
        target.close()


if __name__ == "__main__":
    raise SystemExit(main())
