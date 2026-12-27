"""A2 大纲、作业与公开评分规则检索的独立测试。"""

import json
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from assistant.contracts import Evidence, Lookup
from assistant.policy import agent, skills
from assistant.versions import select_current

REPO_ROOT = Path(__file__).resolve().parents[1]
ACTIVE = {"syllabus": "v2", "assignment": "v1", "grading": "v1"}
FINAL_40 = "期末考试成绩占总评成绩的 40%。"


def forbidden_model(*_args, **_kwargs):
    raise AssertionError("A2 的确定性检索不应调用模型")


class PolicyTests(unittest.TestCase):
    def setUp(self):
        # 使用工作区内的普通目录，避免受限环境无法创建系统临时目录。
        self.root = REPO_ROOT / "local" / "policy-tests" / uuid4().hex
        self.root.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

        self.manifest(ACTIVE)
        self.write("data/CS101/2026-fall/syllabus/v2/sec3.md", FINAL_40)
        self.write(
            "data/CS101/2026-fall/syllabus/v1/sec3.md",
            "期末考试成绩占总评成绩的 50%。",
        )
        self.manifest({"syllabus": "v1"}, term="2025-fall")
        self.write(
            "data/CS101/2025-fall/syllabus/v1/sec3.md",
            "期末考试成绩占总评成绩的 60%。",
        )
        self.write(
            "data/CS101/2026-fall/assignment/v1/assign1-deadline.md",
            "作业一于 2026 年 10 月 15 日 23:59 截止，需在课程平台提交。",
        )
        self.write(
            "data/CS101/2026-fall/assignment/v1/assign2-deadline.md",
            "作业二于 2026 年 11 月 12 日 23:59 截止，需在课程平台提交。",
        )
        self.write(
            "data/CS101/2026-fall/grading/v1/late-submission.md",
            "作业迟交的，每迟交一天扣该次作业成绩的 10%，累计扣分不超过该次作业成绩的 30%。",
        )
        self.write(
            "data/CS101/2026-fall/grading/v1/regrade.md",
            "对公开评分结果有异议的，应在成绩公布后 5 个工作日内通过课程平台申请复核。",
        )

        self.root_patch = patch.object(agent, "ROOT", self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

    def write(self, relative: str, text: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def manifest(self, mapping: dict, *, term: str = "2026-fall") -> None:
        self.write(
            f"data/CS101/{term}/manifest.json",
            json.dumps(mapping, ensure_ascii=False),
        )

    def ask(self, keywords, sources=("syllabus",), *, course="CS101",
            term="2026-fall"):
        lookup = Lookup(course, term, tuple(keywords), tuple(sources))
        return agent.run(lookup, model=forbidden_model)

    def test_only_active_version_and_current_term_are_returned(self):
        lookup = Lookup("CS101", "2026-fall", ("期末", "占多少"), ("syllabus",))
        items = agent.run(lookup, model=forbidden_model)
        expected = Evidence(
            "syllabus", "CS101", "2026-fall", "v2", "sec3", FINAL_40,
        )
        self.assertEqual(items, (expected,))
        self.assertEqual(items[0].ref, "CS101/2026-fall/syllabus/v2#sec3")
        self.assertEqual(
            select_current(lookup, {"syllabus": "v2"}, items), items,
        )

    def test_old_term_is_used_only_when_that_term_is_requested(self):
        items = self.ask(("期末",), term="2025-fall")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].term, "2025-fall")
        self.assertEqual(items[0].version, "v1")
        self.assertIn("60%", items[0].quote)

    def test_missing_manifest_never_falls_back_to_another_version(self):
        self.write(
            "data/CS101/2026-spring/syllabus/v1/sec3.md",
            "期末考试成绩占总评成绩的 30%。",
        )
        self.assertEqual(self.ask(("期末",), term="2026-spring"), ())
        self.assertEqual(self.ask(("期末",), course="CS102"), ())

    def test_unsafe_manifest_version_is_rejected(self):
        self.manifest({"syllabus": "../v2"}, term="2027-spring")
        self.write(
            "data/CS101/2027-spring/syllabus/v2/sec3.md",
            "期末考试成绩占总评成绩的 30%。",
        )
        self.assertEqual(self.ask(("期末",), term="2027-spring"), ())
        self.assertEqual(skills.load_manifest(self.root, "CS101", "2027-spring"), {})

    def test_same_version_conflict_keeps_both_sources(self):
        self.write(
            "data/CS101/2026-fall/syllabus/v2/notice.md",
            "课程通知：期末考核成绩按 50% 计入总评。",
        )
        lookup = Lookup("CS101", "2026-fall", ("期末", "占多少"), ("syllabus",))
        items = agent.run(lookup, model=forbidden_model)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].locator, "sec3")
        self.assertEqual({item.locator for item in items}, {"sec3", "notice"})
        self.assertEqual({item.version for item in items}, {"v2"})
        self.assertIn("40%", next(item.quote for item in items if item.locator == "sec3"))
        self.assertIn("50%", next(item.quote for item in items if item.locator == "notice"))
        self.assertEqual(len({item.ref for item in items}), 2)
        self.assertEqual(
            select_current(lookup, {"syllabus": "v2"}, items), items,
        )

    def test_assignment_deadline_has_version_and_locator(self):
        lookup = Lookup("CS101", "2026-fall", ("作业一", "截止时间"), ("assignment",))
        items = agent.run(lookup, model=forbidden_model)
        self.assertGreaterEqual(len(items), 1)
        item = items[0]
        self.assertEqual(
            (item.source, item.version, item.locator),
            ("assignment", "v1", "assign1-deadline"),
        )
        self.assertIn("2026 年 10 月 15 日 23:59 截止", item.quote)
        self.assertEqual(
            item.ref, "CS101/2026-fall/assignment/v1#assign1-deadline",
        )

    def test_colloquial_unsplit_keyword_still_ranks_the_right_assignment(self):
        items = self.ask(("作业一什么时候截止",), ("assignment",))
        self.assertGreaterEqual(len(items), 1)
        self.assertEqual(items[0].locator, "assign1-deadline")

    def test_public_grading_rule_is_searchable(self):
        items = self.ask(("迟交", "怎么扣分"), ("grading",))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source, "grading")
        self.assertEqual(items[0].locator, "late-submission")
        self.assertIn("10%", items[0].quote)

    def test_no_hit_and_blank_keywords_return_empty_tuple(self):
        self.assertEqual(self.ask(("火星", "气象")), ())
        self.assertEqual(self.ask(()), ())
        self.assertEqual(self.ask(("   ", "，。")), ())
        self.assertEqual(self.ask(("多少", "什么时候")), ())

    def test_slides_unrequested_sources_and_duplicates_are_ignored(self):
        self.assertEqual(self.ask(("期末",), ("slides",)), ())
        items = self.ask(("期末",), ("slides", "syllabus", "syllabus"))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].source, "syllabus")
        self.assertEqual(self.ask(("期末",), ()), ())

    def test_invalid_path_like_lookup_is_rejected(self):
        self.assertEqual(self.ask(("期末",), course="../CS101"), ())
        self.assertEqual(self.ask(("期末",), term=".."), ())

    def test_empty_non_markdown_and_undecodable_files_are_ignored(self):
        self.write("data/CS101/2026-fall/syllabus/v2/empty.md", " \n")
        self.write("data/CS101/2026-fall/syllabus/v2/fake.txt", "期末")
        (self.root / "data/CS101/2026-fall/syllabus/v2/broken.md").write_bytes(
            b"\xff\xfe",
        )
        items = self.ask(("期末",))
        self.assertEqual([item.locator for item in items], ["sec3"])

    def test_shipped_synthetic_materials_map_refs_back_to_original_text(self):
        cases = (
            (Lookup("CS101", "2026-fall", ("期末", "占多少"), ("syllabus",)), "40%"),
            (Lookup("CS101", "2026-fall", ("作业一什么时候截止",), ("assignment",)), "2026 年 10 月 15 日"),
            (Lookup("CS101", "2026-fall", ("迟交", "怎么扣分"), ("grading",)), "10%"),
        )
        for lookup, expected in cases:
            with self.subTest(source=lookup.sources):
                items = skills.retrieve(REPO_ROOT, lookup, active=ACTIVE)
                self.assertGreaterEqual(len(items), 1)
                item = items[0]
                source_file = (
                    REPO_ROOT / "data" / item.course / item.term / item.source
                    / item.version / f"{item.locator}.md"
                )
                self.assertTrue(source_file.is_file(), source_file)
                self.assertEqual(
                    source_file.read_text(encoding="utf-8").strip(), item.quote,
                )
                self.assertIn(expected, item.quote)

    def test_shipped_legacy_examples_can_only_be_selected_explicitly(self):
        current = Lookup("CS101", "2026-fall", ("期末",), ("syllabus",))
        old_draft = skills.retrieve(REPO_ROOT, current, active={"syllabus": "v1"})
        self.assertEqual([item.version for item in old_draft], ["v1"])
        self.assertIn("50%", old_draft[0].quote)

        old_term = Lookup("CS101", "2025-fall", ("期末",), ("syllabus",))
        old_term_items = skills.retrieve(
            REPO_ROOT, old_term, active={"syllabus": "v1"},
        )
        self.assertEqual([item.term for item in old_term_items], ["2025-fall"])
        self.assertIn("60%", old_term_items[0].quote)


if __name__ == "__main__":
    unittest.main()
