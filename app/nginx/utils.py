"""字符串处理，逐行移植 Java 版 ``ToolUtils``。"""

from __future__ import annotations

import re

#: Java: [\s?<>|"#&;'`]
_PATH_UNSAFE = re.compile(r"[\s?<>|\"#&;'`]")


def handle_conf(conf: str | None) -> str | None:
    """修掉 dumper 对「自带花括号的原始参数」多写的分号。

    例：``events {...\\r\\n};`` 会被改成 ``events {...\\r\\n  }``。
    """
    if conf is None or conf == "":
        return conf
    return conf.replace("};", "  }")


def handle_path(path: str | None) -> str | None:
    """路径规范化：反斜杠转正斜杠、合并双斜杠、删除空格与特殊字符。"""
    if path is None or path == "":
        return path
    return _PATH_UNSAFE.sub("", path.replace("\\", "/").replace("//", "/"))


def end_dir(path: str | None) -> str | None:
    if path is None or path == "":
        return path
    return path if path.endswith("/") else path + "/"
