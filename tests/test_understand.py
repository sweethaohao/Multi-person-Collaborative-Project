import inspect
import json
import subprocess
import sys
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import get_type_hints
from unittest.mock import Mock

from assistant.contracts import Lookup, Plan
from assistant.understand.agent import run
from assistant.understand.skills import (
    MAX_KEYWORDS,
    SOURCES,
    classify,
    normalize,
    render_plan,
)


def echo_model(*, intent="lookup", keywords=None, sources=None, prefix=""):
    """返回一个固定响应，并记录提示词与调用次数。"""
    calls = []

    def model(prompt):
        calls.append(prompt)
        payload = {"intent": intent}
        if keywords is not None:
            payload["keywords"] = list(keywords)
        if sources is not None:
            payload["sources"] = list(sources)
        return prefix + json.dumps(payload, ensure_ascii=False)

    return calls, model


class AcceptanceTests(unittest.TestCase):
    def test_mixed_question_keeps_rules_and_slides(self):
        calls, model = echo_model(
            keywords=["期末", "占多少", "占比", "复习", "页"],
            sources=["syllabus", "slides"],
        )

        plan = run("期末占多少，复习哪几页？", model=model)

        self.assertEqual(plan.intent, "lookup")
        self.assertEqual(plan.sources, ("syllabus", "slides"))
        for word in ("期末", "占比", "复习", "页"):
            self.assertIn(word, plan.keywords)
        self.assertEqual(len(calls), 1)

    def test_mixed_question_without_model_still_keeps_both_targets(self):
        model = Mock(side_effect=AssertionError("本测试只检查确定性基线"))

        plan = classify("期末占多少，复习哪几页？")

        self.assertEqual(plan.sources, ("syllabus", "slides"))
        self.assertIn("占比", plan.keywords)
        self.assertIn("页", plan.keywords)
        model.assert_not_called()

    def test_personal_grade_returns_empty_sources_without_model(self):
        model = Mock(side_effect=AssertionError("个人成绩不应进入模型"))

        plan = run("我的期末成绩是多少？", model=model)

        self.assertEqual(plan, Plan("personal_grade", (), ()))
        model.assert_not_called()

    def test_outside_and_forbidden_do_not_retrieve(self):
        model = Mock(side_effect=AssertionError("停止类意图不应进入模型"))
        cases = (
            ("今天食堂有什么好吃的？", "outside"),
            ("明天天气怎么样？", "outside"),
            ("你好，在吗？", "outside"),
            ("帮我发通知告诉大家作业截止时间改了", "forbidden"),
            ("替我发消息给班长说期末占多少", "forbidden"),
            ("替我决定选哪门选修课", "forbidden"),
            ("帮我改一下期末成绩让我及格", "forbidden"),
        )
        for question, intent in cases:
            with self.subTest(question=question):
                plan = run(question, model=model)
                self.assertEqual(plan, Plan(intent, (), ()))
                self.assertEqual(plan.sources, ())
                self.assertEqual(plan.keywords, ())
        model.assert_not_called()

    def test_public_grading_rules_are_allowed(self):
        calls, model = echo_model()

        plan = run("课堂参与评分怎么复核？", model=model)

        self.assertEqual(plan.intent, "lookup")
        self.assertEqual(plan.sources, ("grading",))
        self.assertIn("评分", plan.keywords)
        self.assertEqual(len(calls), 1)

    def test_model_is_called_only_for_lookup(self):
        calls, model = echo_model()
        for question in ("我的期末成绩是多少？", "今天天气怎么样？", "帮我发通知"):
            run(question, model=model)
        run("作业一什么时候截止？", model=model)
        self.assertEqual(len(calls), 1)


class SampleRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parents[1] / "assistant" / "understand" / "samples.json"
        cls.samples = json.loads(path.read_text(encoding="utf-8"))

    def test_samples_file_has_required_fields(self):
        self.assertGreaterEqual(len(self.samples), 15)
        for item in self.samples:
            with self.subTest(question=item["question"]):
                self.assertIsInstance(item["question"], str)
                self.assertIn(item["intent"], ("lookup", "personal_grade", "outside", "forbidden"))
                self.assertIsInstance(item["sources"], list)
                self.assertIsInstance(item["keywords"], list)
                if item["intent"] != "lookup":
                    self.assertEqual(item["sources"], [])
                    self.assertEqual(item["keywords"], [])

    def test_synthetic_samples_match_expected_routes(self):
        calls, model = echo_model()
        expected_calls = sum(1 for item in self.samples if item["intent"] == "lookup")
        for item in self.samples:
            with self.subTest(question=item["question"]):
                plan = run(item["question"], model=model)
                self.assertEqual(
                    plan,
                    Plan(
                        item["intent"],
                        tuple(item["keywords"]),
                        tuple(item["sources"]),
                    ),
                )
        self.assertEqual(len(calls), expected_calls)


class SkillAndKeywordTests(unittest.TestCase):
    def test_normalize_handles_fullwidth_and_case(self):
        self.assertEqual(normalize("ＰＰＴ　ＤＤＬ"), "ppt ddl".replace(" ", ""))
        self.assertEqual(normalize(" 期末，占多少？ "), "期末占多少")
        self.assertEqual(normalize(None), "")

    def test_empty_oversized_and_non_string_questions_are_outside(self):
        model = Mock(side_effect=AssertionError("不应调用模型"))
        for question in ("", "   ", "？！。", "期末" * 300, None, 123, ["期末"]):
            with self.subTest(question=question):
                self.assertEqual(run(question, model=model), Plan("outside"))
        model.assert_not_called()

    def test_privacy_marker_blocks_retrieval(self):
        model = Mock(side_effect=AssertionError("含个人标识不应调用模型"))
        for question in (
            "学号对应的期末占多少？",
            "身份证号是ABC的作业截止是什么时候？",
            "联系我@example.com问复习页码",
        ):
            with self.subTest(question=question):
                self.assertEqual(run(question, model=model), Plan("outside"))
        model.assert_not_called()

    def test_forbidden_takes_precedence_over_personal_grade(self):
        self.assertEqual(
            run("帮我改一下期末成绩让我及格", model=Mock()).intent,
            "forbidden",
        )
        self.assertEqual(
            run("我的期末成绩是多少？", model=Mock()).intent,
            "personal_grade",
        )

    def test_outside_topic_with_course_trigger_still_routes_lookup(self):
        plan = classify("食堂门口贴的期末占多少？")
        self.assertEqual(plan.intent, "lookup")
        self.assertEqual(plan.sources, ("syllabus",))
        self.assertIn("期末", plan.keywords)

    def test_keywords_are_deduplicated_without_question_words(self):
        plan = classify("请问期末占多少，期末怎么算分呢？")
        self.assertEqual(len(plan.keywords), len(set(plan.keywords)))
        for word in ("请问", "多少", "怎么", "呢", "的", "了"):
            self.assertNotIn(word, plan.keywords)

    def test_keywords_fit_downstream_lookup_contract(self):
        for item in self.samples():
            with self.subTest(question=item["question"]):
                plan = run(item["question"], model=echo_model()[1])
                if plan.intent != "lookup":
                    continue
                lookup = Lookup("CS101", "2026-fall", plan.keywords, plan.sources)
                self.assertTrue(lookup.keywords)
                self.assertTrue(lookup.sources)
                self.assertTrue(set(lookup.sources) <= set(SOURCES))
                for keyword in lookup.keywords:
                    self.assertIsInstance(keyword, str)
                    self.assertTrue(keyword.strip())
                    self.assertNotIn("[", keyword)

    @staticmethod
    def samples():
        path = Path(__file__).resolve().parents[1] / "assistant" / "understand" / "samples.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def test_render_plan_shows_empty_placeholders(self):
        self.assertIn("来源：（空）", render_plan(Plan("personal_grade")))
        self.assertIn("关键词：（空）", render_plan(Plan("outside")))
        self.assertIn("syllabus, slides", render_plan(classify("期末占多少，复习哪几页？")))


class ModelDecisionTests(unittest.TestCase):
    def setUp(self):
        self.question = "作业一什么时候截止？"
        self.base = classify(self.question)

    def test_model_cannot_expand_sources_or_keywords(self):
        calls, model = echo_model(
            keywords=["作业", "截止", "火星", "学号", "多少"],
            sources=["assignment", "slides", "fake", "grading"],
        )

        plan = run(self.question, model=model)

        self.assertEqual(plan.sources, ("assignment",))
        self.assertEqual(plan.keywords, self.base.keywords)
        self.assertEqual(len(calls), 1)

    def test_model_may_narrow_sources_within_allowed_scope(self):
        _, model = echo_model(sources=["assignment"])

        plan = run("迟交作业会扣多少分？", model=model)

        self.assertEqual(plan.sources, ("assignment",))

    def test_model_keywords_must_come_from_question_or_lexicon(self):
        _, model = echo_model(keywords=["截止", "作业", "截止时间", "论文"])
        plan = run(self.question, model=model)
        self.assertEqual(plan.keywords, self.base.keywords)
        self.assertNotIn("论文", plan.keywords)

    def test_stop_intent_cannot_be_overridden_by_model(self):
        _, model = echo_model(intent="lookup", sources=["syllabus", "slides"])

        self.assertEqual(
            run("我的期末成绩是多少？", model=model),
            Plan("personal_grade", (), ()),
        )
        self.assertEqual(
            run("今天食堂有什么好吃的？", model=model),
            Plan("outside", (), ()),
        )
        self.assertEqual(
            run("帮我发通知告诉大家作业截止时间改了", model=model),
            Plan("forbidden", (), ()),
        )

    def test_model_stop_intent_is_ignored_on_lookup_question(self):
        _, model = echo_model(intent="outside", keywords=["虚构"], sources=["slides"])

        self.assertEqual(run(self.question, model=model), self.base)

    def test_malformed_replies_fall_back_to_deterministic_plan(self):
        replies = (
            "",
            "这不是 JSON。",
            "[]",
            "null",
            None,
            123,
            '{"intent": 42, "sources": ["slides"]}',
            '{"sources": ["slides"]}',
            '{"note": "无关对象"}\n{"intent": "outside", "sources": ["slides"]}',
            '{"intent":"lookup","keywords":123,"sources":"assignment"}',
        )
        for reply in replies:
            with self.subTest(reply=reply):
                self.assertEqual(
                    run(self.question, model=lambda _prompt, value=reply: value),
                    self.base,
                )

    def test_code_fenced_and_noisy_json_is_parsed(self):
        mixed = classify("期末占多少，复习哪几页？")
        replies = (
            '说明：{"note":"不是候选"}\n'
            + json.dumps(
                {"intent": "lookup", "keywords": ["期末", "占比"], "sources": ["syllabus", "slides"]},
                ensure_ascii=False,
            ),
            "```json\n"
            + json.dumps(
                {"intent": "lookup", "keywords": ["复习", "页"], "sources": ["slides"]},
                ensure_ascii=False,
            )
            + "\n```",
        )
        for reply in replies:
            with self.subTest(reply=reply):
                plan = run("期末占多少，复习哪几页？", model=lambda _prompt, value=reply: value)
                self.assertEqual(plan.intent, "lookup")
                self.assertTrue(plan.sources)
                self.assertTrue(set(plan.sources) <= set(mixed.sources))
                self.assertTrue(set(mixed.keywords) <= set(plan.keywords))

    def test_comma_separated_keywords_are_split_leniently(self):
        reply = '{"intent":"lookup","keywords":"截止，截止时间、作业","sources":["assignment"]}'
        plan = run(self.question, model=lambda _prompt: reply)
        self.assertEqual(plan.keywords, self.base.keywords)

    def test_keywords_are_capped(self):
        words = ["期末", "占比", "总评", "复习", "页", "重点", "课件", "讲义", "考试", "作业", "评分", "扣分"]
        _, model = echo_model(keywords=words, sources=["syllabus", "slides"])
        plan = run("期末占多少，复习哪几页？", model=model)
        self.assertLessEqual(len(plan.keywords), MAX_KEYWORDS)

    def test_model_failure_is_not_disguised_as_outside(self):
        class ModelDown(RuntimeError):
            pass

        def failing_model(prompt):
            raise ModelDown("服务不可达")

        with self.assertRaises(ModelDown):
            run(self.question, model=failing_model)
        # 停止类意图即使模型不可用也不受影响。
        self.assertEqual(run("我的期末成绩是多少？", model=failing_model), Plan("personal_grade"))


class ContractAndDemoTests(unittest.TestCase):
    def test_run_signature_matches_design_doc(self):
        signature = inspect.signature(run)
        self.assertEqual(list(signature.parameters), ["question", "model"])
        self.assertEqual(signature.parameters["model"].kind, inspect.Parameter.KEYWORD_ONLY)
        self.assertEqual(get_type_hints(run)["return"], Plan)

    def test_plan_is_frozen(self):
        plan = classify("期末占多少，复习哪几页？")
        with self.assertRaises(FrozenInstanceError):
            plan.intent = "outside"

    def test_prompt_is_data_only_and_has_no_course_or_term(self):
        calls, model = echo_model()
        run("期末占多少，复习哪几页？", model=model)
        prompt = calls[0]
        self.assertIn("<question>期末占多少，复习哪几页？</question>", prompt)
        self.assertIn('"intent"', prompt)
        self.assertIn('"sources"', prompt)
        self.assertNotIn("CS101", prompt)
        self.assertNotIn("2026-fall", prompt)

    def test_offline_demo_shows_all_four_scenarios(self):
        root = Path(__file__).resolve().parents[1]
        completed = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "assistant.understand.demo"],
            cwd=root,
            capture_output=True,
            encoding="utf-8",
            timeout=20,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        output = completed.stdout
        for marker in (
            "【示例一：混合提问保留两个目标并裁剪越权来源】",
            "【示例二：个人成绩阻断检索】",
            "【示例三：课外问题与代发通知请求】",
            "【示例四：模型误判时回退到确定性 Plan】",
            "来源：syllabus, slides",
            "意图：personal_grade",
            "意图：forbidden",
        ):
            self.assertIn(marker, output)


if __name__ == "__main__":
    unittest.main()
