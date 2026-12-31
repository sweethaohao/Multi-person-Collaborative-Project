"""A1 Agent：模型只提建议，确定性 Skill 决定范围、来源和关键词。"""
from __future__ import annotations

from collections.abc import Callable

from ..contracts import Plan
from . import skills


def run(question: str, *, model: Callable[[str], str]) -> Plan:
    """从脱敏问题生成 Plan。

    停止类意图由确定性规则直接判定，不调用模型，也不产生任何来源。
    检索类意图由模型补充候选关键词与来源，再经程序按本次范围裁剪。
    模型异常原样上抛，由主管区分“模型不可用”和“无效模型响应”。
    """
    base = skills.classify(question)
    if base.intent != "lookup":
        return base
    reply = model(skills.build_prompt(question))
    return skills.validate_decision(reply, question, base)
