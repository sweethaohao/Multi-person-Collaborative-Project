"""公共接口。所有 Agent 通过主管交换不可变数据。"""
from dataclasses import dataclass
from typing import Literal

Source = Literal["syllabus", "grading", "assignment", "slides"]
Intent = Literal["lookup", "personal_grade", "outside", "forbidden"]


@dataclass(frozen=True)
class Query:
    question: str
    course: str
    term: str
    follow_up: bool = False


@dataclass(frozen=True)
class Plan:
    intent: Intent
    keywords: tuple[str, ...] = ()
    sources: tuple[Source, ...] = ()


@dataclass(frozen=True)
class Lookup:
    course: str
    term: str
    keywords: tuple[str, ...]
    sources: tuple[Source, ...]


@dataclass(frozen=True)
class Evidence:
    source: Source
    course: str
    term: str
    version: str
    locator: str
    quote: str

    @property
    def ref(self) -> str:
        return f"{self.course}/{self.term}/{self.source}/{self.version}#{self.locator}"


@dataclass(frozen=True)
class Claim:
    text: str
    refs: tuple[str, ...]
