"""A2：大纲、作业和公开评分规则检索 Agent。

课程、学期和生效版本由程序限定；模型不生成原文或引用。
"""

from pathlib import Path

from ..contracts import Evidence, Lookup
from .skills import retrieve

ROOT = Path(__file__).resolve().parents[2]


def run(lookup: Lookup, *, model) -> tuple[Evidence, ...]:
    """按公共 Lookup 契约检索，保留 ``model`` 参数用于依赖注入。"""
    del model
    return retrieve(ROOT, lookup)
