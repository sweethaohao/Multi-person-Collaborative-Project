"""A4 Agent：模型只提出候选，确定性 Skill 决定哪些结论可以进入答案。"""
from __future__ import annotations

from collections.abc import Callable

from ..contracts import Claim, Evidence, Plan
from . import skills


def run(
    plan: Plan,
    evidence: tuple[Evidence, ...],
    *,
    model: Callable[[str], str],
) -> tuple[Claim, ...]:
    """只从本次计划和有效证据生成 Claim 元组。

    模型异常原样上抛，由调用方区分“模型不可用”和“没有可核验的结论”。
    """
    usable = skills.usable_evidence(plan, evidence)
    if not usable:
        return ()
    reply = model(skills.build_prompt(plan, usable))
    return skills.verify_reply(reply, usable, keywords=plan.keywords)
