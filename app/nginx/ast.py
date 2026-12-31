"""nginx 配置内存模型与输出器。

对齐 ``com.github.odiszapc:nginxparser:0.9.6`` 的行为（逐字节一致）：

- ``NgxParam`` 的字符串形式是 ``值1 值2;``
- ``NgxBlock`` 的字符串形式是 ``头1 头2 {``，子节点缩进 **2 空格**
- 每个节点独占一行，行尾 ``\\n``
- 空块输出 ``events {\\n}\\n``

Java 版在这之上还叠了一层 ``ToolUtils.handleConf``（把 ``};`` 换成 ``  }``），
见 :mod:`.utils`。
"""

from __future__ import annotations

from typing import Iterator, Union


class NgxParam:
    """一行以分号结尾的配置，例如 ``listen 443 ssl;``。"""

    __slots__ = ("values",)

    def __init__(self, *values: str):
        self.values: list[str] = list(values)

    def add_value(self, value: str) -> None:
        self.values.append(value)

    def __str__(self) -> str:
        return " ".join(self.values) + ";"

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"NgxParam({self.values!r})"


class NgxBlock:
    """一个带花括号的配置块，例如 ``server { ... }``。"""

    __slots__ = ("values", "entries")

    def __init__(self, *values: str):
        self.values: list[str] = list(values)
        self.entries: list[NgxEntry] = []

    def add_value(self, value: str) -> None:
        self.values.append(value)

    def add_entry(self, entry: "NgxEntry") -> None:
        self.entries.append(entry)

    def __str__(self) -> str:
        return " ".join(self.values) + " {"

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"NgxBlock({self.values!r}, entries={len(self.entries)})"


class NgxRaw:
    """原样输出的一段配置，用于保留 ``if`` / ``limit_except`` 等结构化参数块。"""

    __slots__ = ("text",)

    def __init__(self, text: str):
        self.text = text.rstrip("\n")

    def __str__(self) -> str:
        return self.text

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"NgxRaw({self.text!r})"


NgxEntry = Union[NgxParam, NgxBlock, NgxRaw]


class NgxConfig:
    """整份配置的根容器（等价于 nginxparser 的 ``NgxConfig``）。"""

    __slots__ = ("entries",)

    def __init__(self) -> None:
        self.entries: list[NgxEntry] = []

    def add_entry(self, entry: NgxEntry) -> None:
        self.entries.append(entry)

    def __iter__(self) -> Iterator[NgxEntry]:
        return iter(self.entries)

    def __len__(self) -> int:
        return len(self.entries)


class NgxDumper:
    """把 :class:`NgxConfig` 输出成 nginx.conf 文本。"""

    PAD = "  "
    LINE_ENDING = "\n"

    def dump(self, config: NgxConfig) -> str:
        chunks: list[str] = []
        self._write_entries(config.entries, 0, chunks)
        return "".join(chunks)

    def dump_block(self, block: NgxBlock) -> str:
        """只输出一个块（Java 版 ``ConfService.buildStr`` 的用法）。"""
        chunks: list[str] = []
        self._write_entries([block], 0, chunks)
        return "".join(chunks)

    def _write_entries(self, entries: list[NgxEntry], level: int, out: list[str]) -> None:
        for entry in entries:
            if isinstance(entry, NgxBlock):
                out.append(self.offset(level))
                out.append(str(entry))
                out.append(self.LINE_ENDING)
                self._write_entries(entry.entries, level + 1, out)
                out.append(self.offset(level))
                out.append("}")
                out.append(self.LINE_ENDING)
            elif isinstance(entry, NgxRaw):
                for line in entry.text.splitlines() or [""]:
                    if line.strip():
                        out.append(self.offset(level))
                        out.append(line)
                    out.append(self.LINE_ENDING)
            else:
                out.append(self.offset(level))
                out.append(str(entry))
                out.append(self.LINE_ENDING)

    def offset(self, level: int) -> str:
        return self.PAD * level
