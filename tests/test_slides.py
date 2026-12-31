import json
import tempfile
import unittest
from pathlib import Path

from assistant.contracts import Lookup
from assistant.slides.agent import run
from assistant.slides.skills import anchor_href, resolve_locator, search_pages


def lookup(keywords=("二分查找",), course="CS101", term="2026-fall",
           sources=("slides",)):
    return Lookup(course, term, keywords, sources)


class SlidesRepoDataTests(unittest.TestCase):
    """用仓库内合成讲义验证验收例子。"""

    def test_hit_page_12_with_clickable_anchor(self):
        result = run(lookup(), model=lambda prompt: '["p12"]')
        self.assertTrue(result)
        top = result[0]
        self.assertEqual(top.locator, "p12")
        self.assertEqual(top.ref, "CS101/2026-fall/slides/v1#p12")
        self.assertIn("二分查找", top.quote)
        # 引用能打开对应原文：定位符解析回生效版讲义文件并带页码锚点。
        path = resolve_locator("CS101", "2026-fall", "p12")
        self.assertIsNotNone(path)
        self.assertIn('<a id="p12"></a>', path.read_text(encoding="utf-8"))
        self.assertEqual(
            anchor_href("CS101", "2026-fall", "p12"),
            "CS101/2026-fall/slides/v1/lecture-search.md#p12",
        )

    def test_same_keyword_only_current_term_and_version(self):
        # 2025-fall 与 2026-fall v0 都有「二分查找」第 12 页，
        # 查询 2026-fall 时只能拿到生效版 v1 的更正后内容。
        result = search_pages(lookup())
        self.assertTrue(result)
        for evidence in result:
            self.assertEqual((evidence.term, evidence.version), ("2026-fall", "v1"))
            self.assertNotIn("旧版", evidence.quote)
            self.assertNotIn("上一学期", evidence.quote)
        self.assertIn("O(log n)", result[0].quote)

    def test_no_match_returns_empty_tuple(self):
        self.assertEqual(run(lookup(("量子计算",)), model=lambda p: '["p12"]'), ())

    def test_non_slides_source_returns_empty(self):
        self.assertEqual(search_pages(lookup(sources=("syllabus",))), ())

    def test_unknown_course_or_term_no_fallback(self):
        self.assertEqual(search_pages(lookup(course="CS999")), ())
        self.assertEqual(search_pages(lookup(term="2027-spring")), ())

    def test_path_traversal_rejected(self):
        self.assertEqual(search_pages(lookup(course="../CS101")), ())
        self.assertEqual(search_pages(lookup(term="../../etc")), ())

    def test_empty_keywords_returns_empty(self):
        self.assertEqual(search_pages(lookup(keywords=())), ())
        self.assertEqual(search_pages(lookup(keywords=("  ",))), ())

    def test_model_cannot_invent_locator(self):
        result = run(lookup(), model=lambda prompt: '["p99", "p12"]')
        self.assertEqual([e.locator for e in result], ["p12"])

    def test_model_says_none_relevant(self):
        self.assertEqual(run(lookup(), model=lambda prompt: "[]"), ())

    def test_model_failure_degrades_to_deterministic(self):
        def boom(prompt):
            raise RuntimeError("model unavailable")

        for model in (boom, lambda prompt: "不是 JSON", None):
            result = run(lookup(), model=model)
            self.assertTrue(result)
            self.assertEqual(result[0].locator, "p12")

    def test_locators_unique_per_version(self):
        result = search_pages(lookup(("查找", "排序", "递归")))
        locators = [e.locator for e in result]
        self.assertEqual(len(locators), len(set(locators)))


class SlidesTempDataTests(unittest.TestCase):
    """临时数据目录验证 manifest 与解析边界。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def write_course(self, manifest, files):
        base = self.root / "CS101" / "2026-fall"
        base.mkdir(parents=True, exist_ok=True)
        if manifest is not None:
            (base / "manifest.json").write_text(
                json.dumps(manifest), encoding="utf-8")
        for relative, text in files.items():
            path = base / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def test_missing_manifest_returns_empty(self):
        self.write_course(None, {
            "slides/v1/a.md": '<a id="p1"></a>\n\n## 第 1 页\n\n二分查找。\n',
        })
        self.assertEqual(search_pages(lookup(), data_root=self.root), ())

    def test_manifest_without_slides_returns_empty(self):
        self.write_course({"syllabus": "v2"}, {
            "slides/v1/a.md": '<a id="p1"></a>\n\n## 第 1 页\n\n二分查找。\n',
        })
        self.assertEqual(search_pages(lookup(), data_root=self.root), ())

    def test_duplicate_page_number_keeps_first(self):
        self.write_course({"slides": "v1"}, {
            "slides/v1/a.md": (
                '<a id="p12"></a>\n\n## 第 12 页\n\n二分查找第一处。\n\n'
                '<a id="p12"></a>\n\n## 第 12 页重复\n\n二分查找第二处。\n'
            ),
        })
        result = search_pages(lookup(), data_root=self.root)
        self.assertEqual(len(result), 1)
        self.assertIn("第一处", result[0].quote)

    def test_content_without_anchor_not_cited(self):
        self.write_course({"slides": "v1"}, {
            "slides/v1/a.md": "# 无页码讲义\n\n二分查找没有页码锚点。\n",
        })
        self.assertEqual(search_pages(lookup(), data_root=self.root), ())

    def test_resolve_unknown_locator(self):
        self.write_course({"slides": "v1"}, {
            "slides/v1/a.md": '<a id="p1"></a>\n\n## 第 1 页\n\n内容。\n',
        })
        self.assertIsNone(resolve_locator("CS101", "2026-fall", "p99",
                                          data_root=self.root))
        self.assertIsNone(anchor_href("CS101", "2026-fall", "sec3",
                                      data_root=self.root))


if __name__ == "__main__":
    unittest.main()
