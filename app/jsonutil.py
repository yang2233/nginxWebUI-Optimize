"""JSON / 命名转换工具。

前端与 Java 版之间的约定：
- JSON 字段是 camelCase，数据库列是 snake_case
- 空值（null）不输出（snack3 的默认行为）
"""

from __future__ import annotations

import json
import re
from typing import Any

_CAMEL_1 = re.compile(r"_([a-z0-9])")
_SNAKE_1 = re.compile(r"(?<!^)(?=[A-Z])")


def camel(key: str) -> str:
    return _CAMEL_1.sub(lambda m: m.group(1).upper(), key)


def snake(key: str) -> str:
    return _SNAKE_1.sub("_", key).lower()


def dumps(value: Any) -> str:
    """等价 Hutool ``JSONUtil.toJsonStr``：紧凑、不转义中文。"""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def loads(text: str | None, default: Any = None) -> Any:
    if text is None or text == "":
        return default
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


def to_dict(obj: Any) -> dict:
    """把 JSON 对象转成 snake_case 的数据库字段字典。"""
    if not isinstance(obj, dict):
        return {}
    return {snake(str(key)): value for key, value in obj.items()}
