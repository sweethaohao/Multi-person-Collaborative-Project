"""A3 课件检索与页码定位（负责人 keeen11111，审查人 Hunshow）。"""
from .agent import run
from .skills import anchor_href, resolve_locator, search_pages

__all__ = ["run", "search_pages", "resolve_locator", "anchor_href"]
