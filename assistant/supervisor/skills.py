import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock

ROUTES = {"A2": ("syllabus", "assignment", "grading"), "A3": ("slides",)}
FIELDS = ("goal", "context", "permission", "output", "criteria", "failure")
_lock = Lock()


def schedule(plan):
    for agent, allowed in ROUTES.items():
        sources = tuple(s for s in allowed if s in plan.sources)
        if sources:
            yield agent, sources


def validate(ticket):
    missing = [k for k in FIELDS if not isinstance(ticket.get(k), str)
               or not ticket[k].strip()]
    if missing:
        raise ValueError("委托缺项 " + ", ".join(missing))


def audit(path: Path, request_id, follow_up, agent, decision, **summary):
    event = dict(time=datetime.now(timezone.utc).isoformat(), request_id=request_id,
                 follow_up=follow_up, agent=agent, decision=decision, **summary)
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(event, ensure_ascii=False) + "\n")
