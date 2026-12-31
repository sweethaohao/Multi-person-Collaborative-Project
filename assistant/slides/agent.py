"""A3 Agent：选择讲义、判断相关性与是否命中。

流程：确定性 Skill 先在指定课程/学期的生效版课件里检索段落并
生成页码锚点；模型只在候选证据中做相关性选择，返回定位符列表。
模型给出的定位符必须属于候选集合，伪造编号直接丢弃；模型不可用
或输出无法解析时降级为确定性检索结果，不编造、不跨学期回退。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..contracts import Evidence, Lookup
from .skills import search_pages

_PROMPT = """你是课件检索的相关性判断器。下面是程序已从指定课程、学期、生效版本课件中检索到的候选段落。
只判断哪些候选与检索关键词相关，返回一个 JSON 数组，元素只能是候选的定位符字符串，例如 ["p12"]。
不要改写段落，不要发明新定位符；都不相关时返回 []。

检索关键词：{keywords}
候选：
{candidates}
"""


def _select_with_model(
    lookup: Lookup, candidates: tuple[Evidence, ...], model
) -> tuple[Evidence, ...] | None:
    """让模型在候选中选择；返回 None 表示降级用确定性结果。"""
    if model is None or not candidates:
        return None
    listing = "\n".join(f"- {e.locator}: {e.quote}" for e in candidates)
    prompt = _PROMPT.format(keywords="、".join(lookup.keywords), candidates=listing)
    try:
        reply = model(prompt)
    except Exception:
        return None  # 模型不可用：降级，不把异常冒充未命中
    if not isinstance(reply, str):
        return None
    match = re.search(r"\[.*?\]", reply, re.DOTALL)
    if not match:
        return None
    try:
        chosen = json.loads(match.group(0))
    except ValueError:
        return None
    if not isinstance(chosen, list) or not all(isinstance(x, str) for x in chosen):
        return None
    allowed = {e.locator for e in candidates}
    selected = {locator for locator in chosen if locator in allowed}
    # 保持确定性检索的相关性顺序；模型说都不相关时尊重其判断，返回空。
    return tuple(e for e in candidates if e.locator in selected)


def run(
    lookup: Lookup, *, model=None, data_root: Path | None = None
) -> tuple[Evidence, ...]:
    """slides.agent.run(lookup, *, model) -> tuple[Evidence, ...]。

    只允许 slides 来源；未命中、来源不符、manifest 缺失均返回空元组。
    data_root 仅供测试注入临时数据目录，主管调用时不传。
    """
    candidates = search_pages(lookup, data_root=data_root)
    if not candidates:
        return ()
    selected = _select_with_model(lookup, candidates, model)
    return candidates if selected is None else selected
