"""金样本测试：Python 生成的 nginx.conf 锁定 Java 版的生成顺序与缩进。

基准文件来自 ``src/test/resources/golden/conf-basic.conf``，由 Java 版
``scripts/golden-conf.ps1`` 通过真实接口生成；随后按产品要求移除了默认代理头
和 ``proxy_redirect``，fixture 已同步更新。其余生成逻辑仍逐字节对齐。
"""

from __future__ import annotations

from app.db import Database
from app.nginx.builder import ConfBuilder
from app.repo import Repo

from .conftest import GOLDEN_CONF


def _normalize(text: str) -> str:
    return text.replace("\r\n", "\n").rstrip() + "\n"


def test_golden_conf_matches_java_output(seeded: Database) -> None:
    with seeded.connect() as conn:
        result = ConfBuilder(Repo(conn)).build_conf(decompose=False)

    actual = _normalize(result.conf)
    expected = _normalize(GOLDEN_CONF.read_text(encoding="utf-8"))

    assert actual == expected, _diff(expected, actual)


def test_defaults_without_server(defaults: Database) -> None:
    """只有默认数据时输出 basic + http 两块，不应出现 server。"""
    with defaults.connect() as conn:
        result = ConfBuilder(Repo(conn)).build_conf(decompose=False)

    assert "worker_processes auto;" in result.conf
    assert "http {" in result.conf
    assert "server {" not in result.conf


def _diff(expected: str, actual: str) -> str:
    exp_lines = expected.split("\n")
    act_lines = actual.split("\n")
    for index in range(max(len(exp_lines), len(act_lines))):
        exp = exp_lines[index] if index < len(exp_lines) else "<缺失>"
        act = act_lines[index] if index < len(act_lines) else "<缺失>"
        if exp != act:
            return f"第 {index + 1} 行不一致\n  期望: {exp!r}\n  实际: {act!r}"
    return "内容一致"
