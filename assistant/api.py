from typing import Annotated, Literal
from pathlib import Path
from fastapi.responses import FileResponse

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, StringConstraints

from .contracts import Query, Claim
from .understand.skills import classify
from .answer.skills import usable_evidence
from .supervisor.agent import Supervisor, discover

app = FastAPI(title="校园课程智能助手", version="0.1.0")
app.state.supervisor = Supervisor(discover())
Key = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    course: Key
    term: Key
    question: Annotated[str, StringConstraints(min_length=1, max_length=500)]
    follow_up: bool = False


class Answer(BaseModel):
    answer: str
    references: list[str]


@app.get("/health")
def health():
    supervisor = getattr(app.state, "supervisor", None)
    return {"status": "ok", "supervisor_ready": supervisor is not None,
            "agents": sorted(getattr(supervisor, "agents", {}))}


@app.post("/ask", responses={503: {"description": "所需智能体或模型不可用"}})
def ask(body: Ask) -> Answer:
    supervisor = getattr(app.state, "supervisor", None)
    if supervisor is None:
        raise HTTPException(503, "主管尚未接入")
    return supervisor(Query(**body.model_dump()))


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(Path(__file__).with_name("index.html"))


def extract(plan, evidence, *, model):
    return tuple(Claim(e.quote, (e.ref,)) for e in usable_evidence(plan, evidence))


@app.post("/web/ask")
def web_ask(body: Ask, mode: Literal["extract", "model"] = "extract"):
    supervisor = app.state.supervisor
    if mode == "extract":
        # 每次使用独立的调度实例，不改变其他用户的模型配置。
        agents = dict(supervisor.agents, A1=lambda question, **kw: classify(question),
                      A4=extract)
        supervisor = Supervisor(agents, root=supervisor.root, model=None)
    return supervisor(Query(**body.model_dump()), explain=True)
