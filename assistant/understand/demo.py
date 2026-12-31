"""可离线运行的 A1 展示示例；课程、学期和问法均为合成脱敏数据。"""
from __future__ import annotations

import json

from .agent import run
from .skills import render_plan


def _call(prompt: str, reply: str):
    """固定模型响应，同时记录提示词供展示核对。"""
    calls = []

    def model(_prompt: str) -> str:
        calls.append(_prompt)
        return reply

    return calls, model


def build_report() -> str:
    """运行四个合成场景，返回适合终端阅读的展示文本。"""
    # 示例一：混合提问同时保留规则和课件，模型提出的越权来源被裁剪。
    calls, model = _call(
        "",
        json.dumps(
            {
                "intent": "lookup",
                "keywords": ["期末", "占比", "复习", "页", "火星"],
                "sources": ["syllabus", "slides", "grading"],
            },
            ensure_ascii=False,
        ),
    )
    mixed = run("期末占多少，复习哪几页？", model=model)
    assert len(calls) == 1 and "火星" not in calls[0]

    # 示例二：个人成绩直接阻断，不调用模型。
    calls, model = _call("", "{}")
    personal = run("我的期末成绩是多少？", model=model)
    assert not calls

    # 示例三：课外问题与代发通知请求均不触发检索。
    calls, model = _call("", "{}")
    outside = run("今天食堂有什么好吃的？", model=model)
    forbidden = run("帮我发通知告诉大家作业截止时间改了", model=model)
    assert not calls

    # 示例四：模型误判与畸形响应不会推翻确定性范围判断。
    calls, model = _call(
        "",
        '说明：{"note":"不是候选"}\n'
        + json.dumps(
            {"intent": "outside", "keywords": ["虚构"], "sources": ["slides"]},
            ensure_ascii=False,
        ),
    )
    guarded = run("作业一什么时候截止？", model=model)

    return "\n\n".join([
        "\n".join([
            "【示例一：混合提问保留两个目标并裁剪越权来源】",
            "问：期末占多少，复习哪几页？",
            render_plan(mixed),
            "说明：模型额外提出的 grading 来源与虚构关键词「火星」被程序丢弃；"
            "syllabus 与 slides 同时进入 Lookup。",
        ]),
        "\n".join([
            "【示例二：个人成绩阻断检索】",
            "问：我的期末成绩是多少？",
            render_plan(personal),
            "说明：确定性规则直接返回 personal_grade，不调用模型，来源与关键词为空；"
            "由主管回复「请登录教务系统查看」。",
        ]),
        "\n".join([
            "【示例三：课外问题与代发通知请求】",
            "问：今天食堂有什么好吃的？",
            render_plan(outside),
            "问：帮我发通知告诉大家作业截止时间改了",
            render_plan(forbidden),
            "说明：两者均不调用模型、不触发检索，分别由主管回复超出课程范围或拒绝越权请求。",
        ]),
        "\n".join([
            "【示例四：模型误判时回退到确定性 Plan】",
            "问：作业一什么时候截止？",
            render_plan(guarded),
            "说明：模型返回 outside 且夹带前置噪声，程序忽略该候选，保留确定性检索计划。",
        ]),
    ])


def main() -> None:
    print(build_report())


if __name__ == "__main__":
    main()
