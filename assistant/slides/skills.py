"""A3 确定性 Skill：课件段落检索与页码锚点。

数据约定（见 docs/design.md「版本与引用」）::

    data/<课程>/<学期>/manifest.json          {"slides": "v1"}
    data/<课程>/<学期>/slides/<版本>/*.md      合成讲义

讲义 Markdown 用 HTML 锚点标记页码，渲染后可点击跳转核对原文::

    <a id="p12"></a>

    ## 第 12 页 二分查找

    正文段落……

检索只进入 Lookup 指定课程、学期的目录，并只读 manifest 登记的
生效版本；旧学期、旧版本即使含相同关键词也不会被读到。查不到
返回空元组，绝不补写内容。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from ..contracts import Evidence, Lookup

# 课程、学期、版本只允许安全字符，阻断 ../ 等路径穿越。
_KEY = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_ANCHOR = re.compile(r'<a\s+id="p(\d+)"\s*></a>')
_HEADING = re.compile(r"^#{1,6}\s+(.*)$")
_DEFAULT_ROOT = Path(__file__).resolve().parents[2] / "data"
MAX_RESULTS = 5


@dataclass(frozen=True)
class Page:
    """一页讲义：页码、标题、正文段落和所在文件。"""

    number: int
    title: str
    paragraphs: tuple[str, ...]
    path: Path

    @property
    def locator(self) -> str:
        return f"p{self.number}"


def _safe(value: str) -> bool:
    return bool(_KEY.match(value or ""))


def active_version(course: str, term: str, *, data_root: Path | None = None) -> str | None:
    """读指定课程学期的 manifest，返回 slides 生效版本；缺失返回 None。"""
    if not (_safe(course) and _safe(term)):
        return None
    root = data_root or _DEFAULT_ROOT
    manifest = root / course / term / "manifest.json"
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    version = data.get("slides") if isinstance(data, dict) else None
    return version if isinstance(version, str) and _safe(version) else None


def slides_dir(course: str, term: str, *, data_root: Path | None = None) -> Path | None:
    """生效版课件目录；manifest 缺失或目录不存在时返回 None，不跨库回退。"""
    version = active_version(course, term, data_root=data_root)
    if version is None:
        return None
    root = data_root or _DEFAULT_ROOT
    directory = root / course / term / "slides" / version
    return directory if directory.is_dir() else None


def parse_pages(path: Path) -> tuple[Page, ...]:
    """把一份讲义 Markdown 切成页。无锚点的内容不产生页码，不引用。"""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ()
    anchors = list(_ANCHOR.finditer(text))
    pages: list[Page] = []
    seen: set[int] = set()
    for index, anchor in enumerate(anchors):
        number = int(anchor.group(1))
        if number in seen:  # 同一版本内定位符必须唯一，重复页码只取第一处
            continue
        seen.add(number)
        end = anchors[index + 1].start() if index + 1 < len(anchors) else len(text)
        title = ""
        paragraphs: list[str] = []
        for block in re.split(r"\n\s*\n", text[anchor.end():end]):
            block = block.strip()
            if not block:
                continue
            heading = _HEADING.match(block)
            if heading and not title and "\n" not in block:
                title = heading.group(1).strip()
                continue
            # 去掉列表/引用标记，保留原文句子作为可核对摘录。
            cleaned = "\n".join(
                re.sub(r"^\s*(?:[-*+]|\d+[.、])\s+", "", line).strip()
                for line in block.splitlines()
            ).strip()
            if cleaned:
                paragraphs.append(cleaned)
        if paragraphs:
            pages.append(Page(number, title, tuple(paragraphs), path))
    return tuple(pages)


def load_pages(course: str, term: str, *, data_root: Path | None = None) -> tuple[Page, ...]:
    directory = slides_dir(course, term, data_root=data_root)
    if directory is None:
        return ()
    pages: list[Page] = []
    seen: set[int] = set()
    for path in sorted(directory.glob("*.md")):
        for page in parse_pages(path):
            if page.number not in seen:
                seen.add(page.number)
                pages.append(page)
    return tuple(sorted(pages, key=lambda p: p.number))


def _terms(keywords: tuple[str, ...]) -> tuple[str, ...]:
    terms: list[str] = []
    for keyword in keywords:
        for term in re.split(r"[\s,，。；;、/]+", (keyword or "").strip()):
            term = term.casefold()
            if term and term not in terms:
                terms.append(term)
    return tuple(terms)


def _score(page: Page, paragraph: str, terms: tuple[str, ...]) -> tuple[int, int]:
    """返回 (命中的不同关键词数, 加权分)。标题命中权重更高。"""
    body = paragraph.casefold()
    title = page.title.casefold()
    matched = 0
    score = 0
    for term in terms:
        in_body = body.count(term)
        in_title = title.count(term)
        if in_body or in_title:
            matched += 1
            score += in_body + 2 * in_title
    return matched, score


def search_pages(
    lookup: Lookup, *, data_root: Path | None = None, limit: int = MAX_RESULTS
) -> tuple[Evidence, ...]:
    """确定性检索：每页取最佳段落，按相关性排序，生成页码锚点证据。"""
    if "slides" not in lookup.sources:
        return ()
    terms = _terms(lookup.keywords)
    version = active_version(lookup.course, lookup.term, data_root=data_root)
    if not terms or version is None:
        return ()
    ranked: list[tuple[int, int, int, Evidence]] = []
    for page in load_pages(lookup.course, lookup.term, data_root=data_root):
        best: tuple[int, int, str] | None = None
        for paragraph in page.paragraphs:
            matched, score = _score(page, paragraph, terms)
            if matched and (best is None or (matched, score) > best[:2]):
                best = (matched, score, paragraph)
        if best is not None:
            evidence = Evidence(
                source="slides",
                course=lookup.course,
                term=lookup.term,
                version=version,
                locator=page.locator,
                quote=best[2],
            )
            ranked.append((best[0], best[1], -page.number, evidence))
    ranked.sort(key=lambda item: item[:3], reverse=True)
    return tuple(item[3] for item in ranked[: max(limit, 0)])


def resolve_locator(
    course: str, term: str, locator: str, *, data_root: Path | None = None
) -> Path | None:
    """把 p12 定位符解析回生效版讲义文件；解析不到返回 None。"""
    match = re.fullmatch(r"p(\d+)", (locator or "").strip())
    if not match:
        return None
    number = int(match.group(1))
    for page in load_pages(course, term, data_root=data_root):
        if page.number == number:
            return page.path
    return None


def anchor_href(
    course: str, term: str, locator: str, *, data_root: Path | None = None
) -> str | None:
    """可点击的原文链接（相对 data 根目录），如 CS101/2026-fall/slides/v1/lecture.md#p12。"""
    path = resolve_locator(course, term, locator, data_root=data_root)
    if path is None:
        return None
    root = data_root or _DEFAULT_ROOT
    try:
        relative = path.resolve().relative_to(root.resolve())
    except ValueError:
        relative = path
    return f"{relative.as_posix()}#{locator.strip()}"
