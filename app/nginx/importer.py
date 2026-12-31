"""把 nginx 配置片段解析成「指令 + 值」参数行。

给基础参数 / HTTP 参数 / Stream 参数 / 参数模板的「导入配置」用。
复用 ``app.nginx.parser``，不追求完整 nginx 文法，只处理：
- ``指令 参数...;``
- ``块 { ... }``（基础参数保留为 events 块；参数模板转成 ``__raw__``）
- 引号、注释、换行
"""

from __future__ import annotations

from .parser import Block, Entry, arg_text, parse

CONTEXTS = {"basic", "http", "stream", "template"}


def _entry_text(entry: Entry, indent: int = 0) -> str:
    pad = " " * indent
    name = entry.raw_name or entry.name
    args = arg_text(entry)
    head = f"{pad}{name}" + (f" {args}" if args else "")
    if not isinstance(entry, Block):
        return head + ";"
    body = "\n".join(_entry_text(child, indent + 4) for child in entry.children)
    return f"{head} {{\n{body}\n{pad}}}"


def _block_value(block: Block) -> str:
    body = "\n".join(_entry_text(child, 4) for child in block.children)
    return "{\n" + body + "\n}"


def _block_name(block: Block) -> str:
    args = arg_text(block).strip()
    name = block.raw_name or block.name
    return f"{name} {args}".strip()


def parse_params(text: str, context: str) -> dict:
    if context not in CONTEXTS:
        raise ValueError("不支持的导入类型")
    if not text or not text.strip():
        raise ValueError("配置内容为空")

    entries = parse(text)
    warnings: list[str] = []

    if context in {"http", "stream"}:
        wrapper = next(
            (entry for entry in entries if isinstance(entry, Block) and entry.name == context),
            None,
        )
        if wrapper is not None:
            entries = wrapper.children
        else:
            # 允许直接粘贴 http 块内部的内容
            entries = [entry for entry in entries if not (isinstance(entry, Block) and entry.name == context)]

    if context == "basic":
        # 基础参数只属于 main 上下文，整份 nginx.conf 里的 http/stream 块不导入
        entries = [
            entry
            for entry in entries
            if not (isinstance(entry, Block) and entry.name in {"http", "stream"})
        ]

    rows: list[dict[str, str]] = []
    for entry in entries:
        if isinstance(entry, Block):
            if context == "template":
                rows.append({"name": "__raw__", "value": _entry_text(entry)})
            elif context in {"http", "stream"}:
                # map / geo / upstream 等块指令：name 保留 "map $host $name" 这样的块头，
                # value 保存花括号内容，生成时还原为块。
                rows.append({"name": _block_name(entry), "value": _block_value(entry)})
            elif context == "basic":
                if entry.name != "events":
                    raise ValueError(
                        f"{entry.name} 属于 http/stream 段，请到对应参数页导入"
                    )
                rows.append({"name": _block_name(entry), "value": _block_value(entry)})
            continue

        value = arg_text(entry).strip()
        if not entry.raw_args and not entry.args:
            warnings.append(f"已跳过无值指令 {entry.name}")
            continue
        rows.append({"name": entry.name, "value": value})

    if not rows:
        raise ValueError("没有解析到可导入的指令")

    return {"rows": rows, "warnings": warnings}
