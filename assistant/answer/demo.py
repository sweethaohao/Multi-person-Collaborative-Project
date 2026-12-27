"""可离线运行的 A4 展示示例；课程、学期和资料均为合成数据。"""
from __future__ import annotations

import json

from ..contracts import Evidence, Plan
from .agent import run
from .skills import render_answer

_SYLLABUS = Evidence(
    source="syllabus",
    course="CS101",
    term="2026-fall",
    version="v2",
    locator="sec3",
    quote="期末成绩占总成绩的40%。",
)
_SLIDES = Evidence(
    source="slides",
    course="CS101",
    term="2026-fall",
    version="v1",
    locator="p12",
    quote="期末复习重点见第12页。",
)
_CONFLICT = Evidence(
    source="syllabus",
    course="CS101",
    term="2026-fall",
    version="v2",
    locator="sec9",
    quote="期末成绩占总成绩的50%。",
)


def _selected(*ids: str) -> str:
    return json.dumps({"selected": list(ids)}, ensure_ascii=False)


def build_report() -> str:
    """运行三个合成场景，返回适合终端阅读的展示文本。"""
    plan = Plan("lookup", ("期末", "复习"), ("syllabus", "slides"))
    evidence = (_SYLLABUS, _SLIDES)

    # 示例一：模型只选择原始句编号，混入不存在的编号也不会进入答案。
    model_reply = _selected("S1", "S99", "S2")
    verified = run(plan, evidence, model=lambda _prompt: model_reply)

    # 示例二：模型只选了 40% 的一边，程序仍应展示同版冲突的全部出处。
    conflict_plan = Plan("lookup", ("期末", "比重"), ("syllabus",))
    conflict_reply = _selected("S1")
    conflicts = run(
        conflict_plan,
        (_SYLLABUS, _CONFLICT),
        model=lambda _prompt: conflict_reply,
    )

    # 示例三：模型没有选中任何有效证据句，调用方输出统一的未查到话术。
    rejected_reply = _selected("S99")
    rejected = run(plan, (_SYLLABUS,), model=lambda _prompt: rejected_reply)

    return "\n\n".join([
        "\n".join([
            "【示例一：带引用的已核验回答】",
            "问：期末怎么算分，复习哪几页？",
            render_answer(verified, evidence),
            "说明：模型只选择句编号，不存在的 S99 被忽略；程序直接取原始句并绑定真实出处，不依赖模型抄写。",
        ]),
        "\n".join([
            "【示例二：同版冲突保留双方引用】",
            "问：期末成绩按哪个比例计算？",
            render_answer(conflicts, (_SYLLABUS, _CONFLICT)),
            "说明：同一学期、同一来源、同一版本的两条资料口径不一致，不能只挑一边作答。",
        ]),
        "\n".join([
            "【示例三：全部结论失效】",
            "问：补考成绩如何计入总评？",
            f"run(...) = {rejected!r}",
            render_answer(rejected, (_SYLLABUS,)),
            "说明：没有选中有效证据句时，A4 不补写结论，由调用方输出未查到。",
        ]),
    ])


def main() -> None:
    print(build_report())


if __name__ == "__main__":
    main()
