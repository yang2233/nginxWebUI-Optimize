"""最小 nginx 配置解析器（只服务于「从 nginx.conf 导入反向代理」）。

不追求语法完备：能正确切分 ``参数;``、``块 { ... }``、引号与注释即可，
对应 Java 版 ``NgxConfig.read`` 在 ``ServerService.importServer`` 里的用法。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'|[{};]|[^\s{};]+')


@dataclass
class Entry:
    name: str
    args: list[str] = field(default_factory=list)
    # 原始 token（保留单/双引号），导入时用于还原引号风格
    raw_args: list[str] = field(default_factory=list, kw_only=True)
    # 第一个 token 的原文；map 的 key 可能是带引号的正则，不能丢引号
    raw_name: str = field(default="", kw_only=True)


@dataclass
class Block(Entry):
    children: list["Entry"] = field(default_factory=list)

    def find_param(self, name: str) -> Entry | None:
        for child in self.children:
            if not isinstance(child, Block) and child.name == name:
                return child
        return None

    def find_blocks(self, name: str) -> list["Block"]:
        return [child for child in self.children if isinstance(child, Block) and child.name == name]

    def value(self) -> str:
        return " ".join(self.args)


def _strip_comments(text: str) -> str:
    out: list[str] = []
    for line in text.splitlines():
        quote = None
        index = 0
        while index < len(line):
            char = line[index]
            if quote:
                if char == quote and (index == 0 or line[index - 1] != "\\"):
                    quote = None
            elif char in "\"'":
                quote = char
            elif char == "#":
                line = line[:index]
                break
            index += 1
        out.append(line)
    return "\n".join(out)


def parse(text: str) -> list[Entry]:
    tokens = _TOKEN.findall(_strip_comments(text))
    position = 0

    def parse_entries(depth: int) -> list[Entry]:
        nonlocal position
        entries: list[Entry] = []
        while position < len(tokens):
            token = tokens[position]
            if token == "}":
                position += 1
                if depth == 0:
                    continue
                return entries

            words: list[str] = []
            while position < len(tokens) and tokens[position] not in (";", "{", "}"):
                words.append(tokens[position])
                position += 1

            if position >= len(tokens):
                break

            terminator = tokens[position]
            position += 1
            if terminator == ";":
                if words:
                    entries.append(
                        Entry(
                            _unquote(words[0]),
                            [_unquote(item) for item in words[1:]],
                            raw_args=words[1:],
                            raw_name=words[0],
                        )
                    )
            elif terminator == "{":
                children = parse_entries(depth + 1)
                if words:
                    entries.append(
                        Block(
                            _unquote(words[0]),
                            [_unquote(item) for item in words[1:]],
                            children,
                            raw_args=words[1:],
                            raw_name=words[0],
                        )
                    )
        return entries

    return parse_entries(0)


def _unquote(token: str) -> str:
    if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'":
        return token[1:-1]
    return token


def arg_text(entry: Entry) -> str:
    """把参数拼回文本；空的带引号参数必须还原成 ``""``，不能丢成空串。"""
    source = entry.raw_args if entry.raw_args else entry.args
    return " ".join('""' if item == "" else item for item in source)
