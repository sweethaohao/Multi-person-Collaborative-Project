"""A2 的确定性 Skill：按课程、学期、来源、生效版本和章节提取规则。

一个章节是一个 UTF-8 Markdown 文件。文件名（不含扩展名）是定位符，
文件正文去掉首尾空白后就是可逐字核对的原文摘录。
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping, Sequence
from pathlib import Path

from ..contracts import Evidence, Lookup

RULE_SOURCES = ("syllabus", "assignment", "grading")
_SEGMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")

# 口语问法中的疑问词。仅在整词匹配或同义词判断失败后用于拆分片段。
_QUESTION_WORDS = (
    "什么时候", "什么时间", "啥时候", "多少", "怎么", "怎样", "如何",
    "哪些", "哪个", "哪里", "哪儿", "何时", "几号", "几时", "是否",
    "请问", "告诉我", "查一下", "查查", "一下", "什么", "吗", "呢", "呀", "吧",
)
_EDGE_FILLERS = "占算交到的是为了有要能可会给把被用去来"

# (概念, 关键词触发片段, 原文中可以支撑该概念的片段)。全部为去除空白和标点后的文本。
_CONCEPTS = (
    (
        "weight",
        ("占多少", "占比", "权重", "比例", "百分比", "怎么算", "如何算", "成绩构成", "算分"),
        ("占总评", "占总成绩", "占总分", "占比", "权重", "成绩构成", "占"),
    ),
    (
        "deadline",
        ("截止", "到期", "何时交", "什么时候交", "deadline", "ddl"),
        ("截止", "到期", "deadline", "ddl"),
    ),
    (
        "late",
        ("迟交", "晚交", "逾期", "补交"),
        ("迟交", "晚交", "逾期", "补交"),
    ),
    (
        "submission",
        ("怎么交", "提交方式", "提交", "上传"),
        ("提交", "上传"),
    ),
)


def _compact(value: str) -> str:
    """统一全半角/大小写后去掉空白与标点，便于中文和英文关键词匹配。"""
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(char for char in normalized if char.isalnum())


def _safe_segment(value: object) -> bool:
    return isinstance(value, str) and _SEGMENT.fullmatch(value) is not None


def load_manifest(root: Path, course: str, term: str) -> dict[str, str]:
    """读取生效版本清单；A2 只读取自己获准的三类来源。

    清单由 A0 维护。缺失、损坏、非对象或版本名不安全的项一律忽略，绝不回退到旧版。
    """
    if not _safe_segment(course) or not _safe_segment(term):
        return {}
    path = Path(root) / "data" / course / term / "manifest.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    active: dict[str, str] = {}
    for source in RULE_SOURCES:
        version = data.get(source)
        if _safe_segment(version):
            active[source] = version
    return active


def _pieces(term: str) -> tuple[str, ...]:
    """从口语关键词中取仍有检索意义的片段（输入已 compact）。"""
    cleaned = term
    for word in _QUESTION_WORDS:
        cleaned = cleaned.replace(word, " ")
    pieces: list[str] = []
    for raw in cleaned.split():
        piece = raw.strip(_EDGE_FILLERS)
        if len(piece) >= 2 and piece not in pieces:
            pieces.append(piece)
    return tuple(pieces)


def _match_strength(term: str, haystack: str) -> int:
    pieces = _pieces(term)
    concepts = [
        (triggers, evidence)
        for _name, triggers, evidence in _CONCEPTS
        if any(trigger in term for trigger in triggers)
    ]
    if not pieces and not concepts:
        return 0
    strength = 0
    if term in haystack:
        strength += 1
    for _triggers, evidence in concepts:
        if any(fragment in haystack for fragment in evidence):
            strength += 1
    strength += sum(1 for piece in pieces if len(piece) >= 2 and piece in haystack)
    return strength


def _score(keywords: Sequence[str], haystack: str) -> int:
    seen: set[str] = set()
    score = 0
    for keyword in keywords:
        if not isinstance(keyword, str):
            continue
        term = _compact(keyword)
        if not term or term in seen:
            continue
        seen.add(term)
        score += _match_strength(term, haystack)
    return score


def _section_files(folder: Path) -> list[Path]:
    try:
        files = [
            path for path in folder.iterdir()
            if path.is_file() and path.suffix.lower() == ".md" and path.stem
        ]
    except OSError:
        return []
    return sorted(files, key=lambda path: (path.stem.casefold(), path.name))


def retrieve(
    root: Path,
    lookup: Lookup,
    active: Mapping[str, str] | None = None,
) -> tuple[Evidence, ...]:
    """检索 A2 获准的三类来源并返回带原文的证据。

    只读取 lookup.course / lookup.term 与生效版本对应的目录；其他学期、
    旧版本、未请求来源和 slides 不会被打开。每个来源按匹配度从高到低返回
    全部命中，不丢弃得分较低的命中，以免漏掉同版冲突的另一方；
    没有命中时返回空元组。
    """
    root = Path(root)
    if not _safe_segment(lookup.course) or not _safe_segment(lookup.term):
        return ()

    requested: list[str] = []
    for source in lookup.sources:
        if source in RULE_SOURCES and source not in requested:
            requested.append(source)
    if not requested:
        return ()

    keywords = tuple(
        keyword for keyword in lookup.keywords
        if isinstance(keyword, str) and _compact(keyword)
    )
    if not keywords:
        return ()

    if active is None:
        active = load_manifest(root, lookup.course, lookup.term)

    results: list[Evidence] = []
    for source in requested:
        version = active.get(source)
        if not _safe_segment(version):
            continue
        folder = root / "data" / lookup.course / lookup.term / source / version
        if not folder.is_dir():
            continue

        hits: list[tuple[int, str, Evidence]] = []
        for path in _section_files(folder):
            try:
                quote = path.read_text(encoding="utf-8").strip()
            except (OSError, UnicodeError):
                continue
            if not quote:
                continue
            locator = path.stem
            score = _score(keywords, _compact(f"{locator} {quote}"))
            if score:
                evidence = Evidence(
                    source=source,
                    course=lookup.course,
                    term=lookup.term,
                    version=version,
                    locator=locator,
                    quote=quote,
                )
                hits.append((score, locator, evidence))

        if not hits:
            continue
        hits.sort(key=lambda hit: (-hit[0], hit[1]))
        results.extend(evidence for _score, _locator, evidence in hits)

    return tuple(results)
