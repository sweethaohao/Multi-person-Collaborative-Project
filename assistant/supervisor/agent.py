import json
import re
from importlib import import_module
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException
from pydantic import TypeAdapter

from ..contracts import Claim, Evidence, Lookup, Plan, Query
from ..versions import select_current
from . import skills
from .models import ModelUnavailable, chat

ROOT = Path(__file__).resolve().parents[2]
MODULES = dict(A1="understand", A2="policy", A3="slides", A4="answer")
OUTPUT = {"A1": Plan, "A2": tuple[Evidence, ...],
          "A3": tuple[Evidence, ...], "A4": tuple[Claim, ...]}
RULES = {
    "A1": ("识别意图", "只读脱敏问题", "意图及来源合法"),
    "A2": ("查课程规则", "只读大纲、作业和评分规则", "本学期有效章节"),
    "A3": ("查课件", "只读课件", "本学期有效页码"),
    "A4": ("合成答案", "只读计划与有效证据", "每句可追溯"),
}
STOP = {"personal_grade": "请登录教务系统查看",
        "outside": "该问题超出课程范围，请联系助教。",
        "forbidden": "仅提供课程咨询，不能代做决定、生成成绩或发送通知。"}
EMPTY = "本学期课程资料中未查到相关内容，请向助教确认。"


def discover():
    agents = {}
    for key, name in MODULES.items():
        package = f"assistant.{name}"
        try:
            agents[key] = import_module(package + ".agent").run
        except ModuleNotFoundError as exc:
            if exc.name not in (package, package + ".agent"):
                raise
    return agents


class Supervisor:
    def __init__(self, agents, root=ROOT, model=chat):
        self.agents, self.root, self.model = agents, root, model
        self.catalog = {(p.parent.parent.name, p.parent.name):
                        json.loads(p.read_text(encoding="utf-8"))
                        for p in (root / "data").glob("*/*/manifest.json")}

    def __call__(self, query: Query, *, explain=False):
        rid = uuid4().hex
        steps = []
        evidence = ()

        def log(agent, decision, **summary):
            steps.append(dict(agent=agent, decision=decision, hits=summary.get("hits")))
            skills.audit(self.root / "local/audit.jsonl", rid, query.follow_up,
                         agent, decision, **summary)

        def finish(text, decision, refs=()):
            log("A0", decision, refs=list(refs))
            result = {"answer": text, "references": list(refs)}
            if explain:
                result.update(steps=steps, request_id=rid,
                              excerpts={e.ref: e.quote for e in evidence if e.ref in refs})
            return result

        def invoke(key, *args):
            goal, permission, criteria = RULES[key]
            context = ",".join(type(x).__name__ for x in args)
            ticket = dict(goal=goal, context=context, permission=permission,
                          output=str(OUTPUT[key]), criteria=criteria,
                          failure="跳过失败来源" if key in skills.ROUTES else "停止回答")
            try:
                skills.validate(ticket)
                if key not in self.agents:
                    log(key, "not_installed")
                    return None
                result = self.agents[key](*args, model=self.model)
                return TypeAdapter(OUTPUT[key]).validate_python(result, strict=True)
            except Exception as exc:
                # 业务模块故障隔离，异常正文可能包含原文或凭据。
                code = "model_unavailable" if isinstance(exc, ModelUnavailable) else type(exc).__name__
                log(key, "failed", error=code, context=context)
                return None

        def unavailable():
            log("A0", "unavailable")
            raise HTTPException(503, "所需智能体或模型不可用，请稍后重试。")

        if re.search(r"(我|他|她|同学|学号).{0,12}(成绩|得了|多少分|考了|挂科)|查.{0,3}成绩", query.question):
            return finish(STOP["personal_grade"], "personal_grade")
        if re.search(r"学号|身份证|手机号|\d{7,}|@", query.question):
            return finish("请去除个人信息后再提问。", "privacy")
        plan = invoke("A1", query.question)
        if plan is None:
            unavailable()
        log("A1", plan.intent, sources=plan.sources)
        if plan.intent in STOP:
            return finish(STOP[plan.intent], plan.intent)

        active = self.catalog.get((query.course, query.term))
        if not active:
            return finish(EMPTY, "unknown_course_term")
        evidence, failed = (), []
        for key, sources in skills.schedule(plan):
            lookup = Lookup(query.course, query.term, plan.keywords, sources)
            items = invoke(key, lookup)
            if items is None:
                failed.append(key)
                continue
            valid = select_current(lookup, active, items)
            log(key, "version_checked", sources=sources, hits=len(valid),
                rejected=len(items)-len(valid), refs=[e.ref for e in valid])
            evidence += valid
        if not evidence:
            if failed:
                unavailable()
            return finish("课件里没找到相关内容。" if plan.sources == ("slides",)
                          else EMPTY, "no_hits")

        claims = invoke("A4", plan, evidence)
        if claims is None:
            unavailable()
        allowed = {e.ref for e in evidence}
        lines, refs = [], {}
        for claim in claims:
            if (claim.text.strip() and claim.refs and set(claim.refs) <= allowed
                    and not re.search(r"[\[\]\r\n]", claim.text)):
                lines.append(claim.text + "".join(f"[{r}]" for r in claim.refs))
                refs.update(dict.fromkeys(claim.refs))
        log("A4", "references_checked", accepted=len(lines), rejected=len(claims)-len(lines))
        if not lines:
            return finish(EMPTY, "unsupported")
        if failed:
            lines.append("部分资料暂时无法检索，以上仅列出已核实内容。")
        return finish("\n".join(lines), "partial" if failed else "answered", refs)
