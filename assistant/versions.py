from .contracts import Evidence, Lookup, Source


def select_current(request: Lookup, active: dict[Source, str],
                   items: tuple[Evidence, ...]) -> tuple[Evidence, ...]:
    """active 由主管按课程和学期加载。缺少生效版本时拒绝引用。"""
    return tuple(e for e in items if (
        e.course == request.course and e.term == request.term
        and e.source in request.sources
        and e.version.strip() and active.get(e.source) == e.version
        and e.locator.strip() and e.quote.strip()
    ))
