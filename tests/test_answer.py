import json
import subprocess
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

from assistant.answer.agent import run
from assistant.answer.skills import render_answer
from assistant.contracts import Claim, Evidence, Plan


def model_reply(*claims):
    """返回一个固定模型响应，并记录调用次数。"""
    rows = [{"text": text, "refs": list(refs)} for text, refs in claims]
    calls = []

    def fake_model(prompt):
        calls.append(prompt)
        return json.dumps({"claims": rows}, ensure_ascii=False)

    return calls, fake_model


class AnswerVerificationTests(unittest.TestCase):
    def setUp(self):
        self.plan = Plan("lookup", ("期末",), ("syllabus",))
        self.current = Evidence(
            "syllabus", "CS101", "2026-fall", "v2", "sec3", "期末成绩占总成绩的40%。"
        )

    def test_supported_claim_is_rebound_to_real_evidence(self):
        calls, model = model_reply((
            "期末成绩占总成绩的40%。",
            ("CS101/2026-fall/syllabus/v9#fabricated",),
        ))

        result = run(self.plan, (self.current,), model=model)

        self.assertEqual(result, (Claim("期末成绩占总成绩的40%。", (self.current.ref,)),))
        self.assertEqual(len(calls), 1)
        self.assertIn(self.current.ref, calls[0])
        self.assertIn(self.current.quote, calls[0])

    def test_hallucinated_number_is_not_output(self):
        _, model = model_reply(("期末成绩占总成绩的60%。", (self.current.ref,)))

        self.assertEqual(run(self.plan, (self.current,), model=model), ())
        self.assertEqual(self.current.ref, "CS101/2026-fall/syllabus/v2#sec3")

    def test_inline_fake_citation_is_removed_before_support_check(self):
        _, model = model_reply((
            "期末成绩占总成绩的40%。[CS101/2026-fall/syllabus/v9#fake]",
            (),
        ))

        self.assertEqual(
            run(self.plan, (self.current,), model=model),
            (Claim("期末成绩占总成绩的40%。", (self.current.ref,)),),
        )

    def test_no_valid_candidate_returns_empty_tuple(self):
        _, model = model_reply(
            ("期末成绩占总成绩的60%。", (self.current.ref,)),
            ("老师已经决定把期末占比提高到一半。", ()),
        )

        result = run(self.plan, (self.current,), model=model)

        self.assertEqual(result, ())
        self.assertIsInstance(result, tuple)


class ProtocolAndBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.plan = Plan("lookup", ("期末",), ("syllabus",))
        self.current = Evidence(
            "syllabus", "CS101", "2026-fall", "v2", "sec3", "期末成绩占总成绩的40%。"
        )

    def test_only_allowed_evidence_enters_prompt_and_output(self):
        slide = Evidence(
            "slides", "CS101", "2026-fall", "v1", "p12", "期末复习重点见第12页。"
        )
        calls, model = model_reply((slide.quote, (slide.ref,)), (self.current.quote, ()))

        result = run(self.plan, (self.current, slide), model=model)

        self.assertEqual(result, (Claim(self.current.quote, (self.current.ref,)),))
        self.assertNotIn(slide.quote, calls[0])
        self.assertNotIn(slide.ref, calls[0])
        self.assertIn(self.current.quote, calls[0])

    def test_no_model_call_for_other_intent_empty_plan_or_empty_evidence(self):
        model = Mock(side_effect=AssertionError("不应调用模型"))
        cases = (
            (Plan("lookup", ("期末",), ()), (self.current,)),
            (Plan("personal_grade", ("期末",), ("syllabus",)), (self.current,)),
            (self.plan, ()),
            (self.plan, (replace(self.current, quote="   "),)),
        )
        for plan, evidence in cases:
            with self.subTest(plan=plan, evidence=evidence):
                self.assertEqual(run(plan, evidence, model=model), ())
        model.assert_not_called()

    def test_model_failure_is_not_disguised_as_no_result(self):
        class ModelDown(RuntimeError):
            pass

        def failing_model(prompt):
            raise ModelDown("服务不可达")

        with self.assertRaises(ModelDown):
            run(self.plan, (self.current,), model=failing_model)

    def test_malformed_model_replies_yield_empty_tuple_without_exception(self):
        replies = (
            "",
            "这不是 JSON，也没有证据原句。",
            '{"claims": "oops"}',
            '{"claims": [{"text": 123, "refs": []}]}',
            "[] trailing",
            None,
        )
        for reply in replies:
            with self.subTest(reply=reply):
                self.assertEqual(
                    run(self.plan, (self.current,), model=lambda _prompt, value=reply: value),
                    (),
                )

    def test_code_fenced_json_is_accepted(self):
        reply = "```json\n" + json.dumps(
            {"claims": [{"text": self.current.quote, "refs": []}]},
            ensure_ascii=False,
        ) + "\n```"

        self.assertEqual(
            run(self.plan, (self.current,), model=lambda _prompt: reply),
            (Claim(self.current.quote, (self.current.ref,)),),
        )

    def test_plain_text_fallback_removes_citations_and_drops_unsupported_line(self):
        slide = Evidence(
            "slides", "CS101", "2026-fall", "v1", "p12", "期末复习重点见第12页。"
        )
        plan = Plan("lookup", ("期末",), ("syllabus", "slides"))
        reply = (
            "思考如下。\n"
            "- 期末成绩占总成绩的60%。[CS101/2026-fall/syllabus/v9#fake]\n"
            "2. 期末复习重点见第12页。\n"
        )

        self.assertEqual(
            run(plan, (self.current, slide), model=lambda _prompt: reply),
            (Claim(slide.quote, (slide.ref,)),),
        )

    def test_changed_negation_or_dropped_condition_is_not_entailed(self):
        allowed = replace(
            self.current,
            quote="期末考试允许使用计算器，但必须在答题卡上填写姓名。",
        )
        _, model = model_reply(
            ("期末考试使用计算器。", ()),
            ("期末考试不允许使用计算器。", ()),
            ("期末考试允许使用计算器。", ()),
        )

        self.assertEqual(run(self.plan, (allowed,), model=model), ())

    def test_whitespace_and_punctuation_width_do_not_change_support(self):
        _, model = model_reply((" 期末成绩占总成绩的40％ ", ()))

        self.assertEqual(
            run(self.plan, (self.current,), model=model),
            (Claim(self.current.quote, (self.current.ref,)),),
        )

    def test_source_sentence_without_final_mark_is_returned_with_period(self):
        evidence = replace(self.current, quote="期末成绩占总成绩的40%")
        _, model = model_reply((evidence.quote, ()))

        self.assertEqual(
            run(self.plan, (evidence,), model=model),
            (Claim("期末成绩占总成绩的40%。", (evidence.ref,)),),
        )

    def test_multi_sentence_evidence_is_split_and_deduplicated(self):
        evidence = replace(
            self.current, quote="期末成绩占总成绩的40%。考试为闭卷。"
        )
        _, selected = model_reply(("考试为闭卷。", ("fake",)), ("考试为闭卷。", ()))
        self.assertEqual(
            run(self.plan, (evidence,), model=selected),
            (Claim("考试为闭卷。", (evidence.ref,)),),
        )

        _, both = model_reply((evidence.quote, ("fake",)))
        self.assertEqual(
            run(self.plan, (evidence,), model=both),
            (
                Claim("期末成绩占总成绩的40%。", (evidence.ref,)),
                Claim("考试为闭卷。", (evidence.ref,)),
            ),
        )

    def test_abbreviated_titles_do_not_split_a_sentence(self):
        evidence = replace(self.current, quote="期末考试由Dr. Li命题。")
        _, model = model_reply((evidence.quote, ("fake",)))

        self.assertEqual(
            run(self.plan, (evidence,), model=model),
            (Claim(evidence.quote, (evidence.ref,)),),
        )

    def test_ascii_periods_form_sentence_boundaries_without_following_space(self):
        evidence = replace(
            self.current, quote="期末成绩占总成绩的40%.考试为闭卷."
        )
        _, selected_one = model_reply(("期末成绩占总成绩的40%.", ()))
        self.assertEqual(
            run(self.plan, (evidence,), model=selected_one),
            (Claim("期末成绩占总成绩的40%.", (evidence.ref,)),),
        )

        _, selected_all = model_reply((evidence.quote, ()))
        self.assertEqual(
            run(self.plan, (evidence,), model=selected_all),
            (
                Claim("期末成绩占总成绩的40%.", (evidence.ref,)),
                Claim("考试为闭卷.", (evidence.ref,)),
            ),
        )

    def test_evidence_metadata_cannot_inject_malformed_reference_text(self):
        model = Mock(side_effect=AssertionError("不应调用模型"))
        malformed = (
            replace(self.current, locator="sec\n3]"),
            replace(self.current, course="CS[101]"),
            replace(self.current, term="2026\nfall"),
        )
        for evidence in malformed:
            with self.subTest(evidence=evidence):
                self.assertEqual(run(self.plan, (evidence,), model=model), ())
        model.assert_not_called()

    def test_selector_response_uses_original_text_and_real_reference(self):
        evidence = replace(
            self.current, quote="期末成绩占总成绩的40%。考试为闭卷。"
        )
        reply = json.dumps({"selected": ["S2"]}, ensure_ascii=False)

        result = run(self.plan, (evidence,), model=lambda _prompt: reply)

        self.assertEqual(result, (Claim("考试为闭卷。", (evidence.ref,)),))

    def test_selector_ignores_unknown_ids_and_deduplicates_choices(self):
        second = Evidence(
            "syllabus", "CS101", "2026-fall", "v2", "sec8", "平时作业共需提交12次。"
        )
        reply = json.dumps(
            {"selected": ["s2", "S1", "S1", "S99", "fake-ref", 3]},
            ensure_ascii=False,
        )

        result = run(
            self.plan, (self.current, second), model=lambda _prompt: reply
        )

        self.assertEqual(
            result,
            (
                Claim(self.current.quote, (self.current.ref,)),
                Claim(second.quote, (second.ref,)),
            ),
        )

    def test_prompt_lists_stable_sentence_ids_for_model_selection(self):
        evidence = replace(
            self.current, quote="期末成绩占总成绩的40%。考试为闭卷。"
        )
        reply = json.dumps({"selected": ["S1"]}, ensure_ascii=False)
        calls = []

        def model(prompt):
            calls.append(prompt)
            return reply

        run(self.plan, (evidence,), model=model)

        self.assertIn('"id": "S1"', calls[0])
        self.assertIn('"id": "S2"', calls[0])
        self.assertIn('"selected"', calls[0])
        self.assertIn("期末成绩占总成绩的40%。", calls[0])
        self.assertIn("考试为闭卷。", calls[0])

    def test_unrelated_json_before_claims_is_skipped(self):
        claims = json.dumps(
            {"claims": [{"text": self.current.quote, "refs": []}]},
            ensure_ascii=False,
        )
        replies = (
            '说明：{"note":"不是候选"}\n' + claims,
            '["说明", 1]\n' + claims,
            '{"claims":"oops"}\n' + claims,
        )
        for reply in replies:
            with self.subTest(reply=reply):
                self.assertEqual(
                    run(self.plan, (self.current,), model=lambda _prompt, value=reply: value),
                    (Claim(self.current.quote, (self.current.ref,)),),
                )

    def test_unrelated_json_before_selection_is_skipped(self):
        reply = (
            '{"note":{"nested":true}}\n'
            + json.dumps({"selected": ["S1"]}, ensure_ascii=False)
        )

        self.assertEqual(
            run(self.plan, (self.current,), model=lambda _prompt: reply),
            (Claim(self.current.quote, (self.current.ref,)),),
        )

    def test_malformed_outer_json_does_not_leak_nested_candidate(self):
        evidence = replace(
            self.current, quote="期末成绩占总成绩的40%。考试为闭卷。"
        )
        replies = (
            '{"claims":[{"text":"期末成绩占总成绩的40%。","refs":[]}],}\n'
            + json.dumps({"selected": ["S2"]}, ensure_ascii=False),
            '{"claims":[{"text":"期末成绩占总成绩的40%。","refs":[]}]\n'
            + json.dumps({"selected": ["S2"]}, ensure_ascii=False),
        )
        for reply in replies:
            with self.subTest(reply=reply):
                self.assertEqual(
                    run(self.plan, (evidence,), model=lambda _prompt, value=reply: value),
                    (Claim("考试为闭卷。", (evidence.ref,)),),
                )

    def test_malformed_claims_rows_do_not_shadow_later_selection(self):
        replies = (
            '{"claims":[{"text":123}]}\n'
            + json.dumps({"selected": ["S1"]}, ensure_ascii=False),
            '[{"text":123}]\n'
            + json.dumps({"selected": ["S1"]}, ensure_ascii=False),
        )
        for reply in replies:
            with self.subTest(reply=reply):
                self.assertEqual(
                    run(self.plan, (self.current,), model=lambda _prompt, value=reply: value),
                    (Claim(self.current.quote, (self.current.ref,)),),
                )

    def test_explicit_empty_selection_is_authoritative(self):
        later = json.dumps(
            {"claims": [{"text": self.current.quote, "refs": []}]},
            ensure_ascii=False,
        )
        for first in ('{"selected":[]}', '{"claims":[]}'):
            with self.subTest(first=first):
                reply = first + "\n" + later
                self.assertEqual(
                    run(self.plan, (self.current,), model=lambda _prompt, value=reply: value),
                    (),
                )

    def test_comma_separated_selector_string_is_split_leniently(self):
        evidence = replace(
            self.current, quote="期末成绩占总成绩的40%。考试为闭卷。"
        )
        replies = (
            '{"selected":"S1, S2"}',
            '{"selected":"S1，S2"}',
            '{"selected":["S1、S2"]}',
        )
        for reply in replies:
            with self.subTest(reply=reply):
                self.assertEqual(
                    run(self.plan, (evidence,), model=lambda _prompt, value=reply: value),
                    (
                        Claim("期末成绩占总成绩的40%。", (evidence.ref,)),
                        Claim("考试为闭卷。", (evidence.ref,)),
                    ),
                )


class ConflictTests(unittest.TestCase):
    def setUp(self):
        self.plan = Plan("lookup", ("期末", "占比"), ("syllabus", "slides"))
        self.first = Evidence(
            "syllabus", "CS101", "2026-fall", "v2", "sec3", "期末成绩占总成绩的40%。"
        )
        self.second = replace(
            self.first, locator="sec7", quote="期末成绩占总成绩的50%。"
        )
        self.expected = Claim(
            "同一版本的课程资料存在冲突：一处写“期末成绩占总成绩的40%”，"
            "另一处写“期末成绩占总成绩的50%”，请以老师课堂通知为准。",
            (self.first.ref, self.second.ref),
        )

    def test_same_version_numeric_conflict_keeps_both_refs_even_if_model_picks_one(self):
        _, model = model_reply((self.first.quote, (self.first.ref,)))

        result = run(self.plan, (self.first, self.second), model=model)

        self.assertEqual(result, (self.expected,))
        self.assertEqual(result[0].text.count("。"), 1)
        self.assertIn("以老师课堂通知为准", result[0].text)

    def test_conflict_notice_does_not_depend_on_model_listing_both_sides(self):
        _, model = model_reply(("补考一定通过。", ()))

        self.assertEqual(
            run(self.plan, (self.first, self.second), model=model),
            (self.expected,),
        )

    def test_conflict_is_emitted_alongside_unrelated_verified_claim(self):
        slide = Evidence(
            "slides", "CS101", "2026-fall", "v1", "p12", "期末复习重点见第12页。"
        )
        _, model = model_reply((self.first.quote, (self.first.ref,)), (slide.quote, ()))

        self.assertEqual(
            run(self.plan, (self.first, self.second, slide), model=model),
            (self.expected, Claim(slide.quote, (slide.ref,))),
        )

    def test_negated_rule_conflicts_with_affirmative_rule(self):
        allowed = Evidence(
            "syllabus", "CS101", "2026-fall", "v2", "sec5", "期末考试允许使用计算器。"
        )
        denied = replace(
            allowed, locator="sec6", quote="期末考试不允许使用计算器。"
        )
        _, model = model_reply((allowed.quote, (allowed.ref,)))

        result = run(self.plan, (allowed, denied), model=model)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].refs, (allowed.ref, denied.ref))
        self.assertIn("允许使用计算器", result[0].text)
        self.assertIn("不允许使用计算器", result[0].text)
        self.assertIn("以老师课堂通知为准", result[0].text)

    def test_different_topics_are_not_marked_as_conflict(self):
        homework = replace(
            self.first, locator="sec4", quote="平时作业共需提交12次。"
        )
        _, model = model_reply((self.first.quote, ()), (homework.quote, ()))

        result = run(self.plan, (self.first, homework), model=model)

        self.assertEqual(
            result,
            (
                Claim(self.first.quote, (self.first.ref,)),
                Claim(homework.quote, (homework.ref,)),
            ),
        )
        self.assertNotIn("通知为准", "".join(claim.text for claim in result))

    def test_duplicate_same_fact_is_support_not_conflict(self):
        duplicate = replace(self.first, locator="sec8")
        _, model = model_reply((self.first.quote, ()))

        result = run(self.plan, (self.first, duplicate), model=model)

        self.assertEqual(
            result,
            (Claim(self.first.quote, (self.first.ref, duplicate.ref)),),
        )

    def test_each_conflicting_sentence_is_reported_for_same_pair_of_sources(self):
        first = replace(
            self.first,
            quote="期末成绩占总成绩的40%。作业成绩占总成绩的10%。",
        )
        second = replace(
            self.second,
            quote="期末成绩占总成绩的50%。作业成绩占总成绩的15%。",
        )
        _, model = model_reply()
        plan = Plan("lookup", ("期末", "作业", "占比"), ("syllabus",))

        result = run(plan, (first, second), model=model)

        self.assertEqual(len(result), 2)
        self.assertIn("40%", result[0].text)
        self.assertIn("50%", result[0].text)
        self.assertIn("10%", result[1].text)
        self.assertIn("15%", result[1].text)
        self.assertEqual(result[0].refs, (first.ref, second.ref))
        self.assertEqual(result[1].refs, (first.ref, second.ref))

    def test_common_weight_phrasings_and_chinese_numerals_are_aligned_for_conflict_check(self):
        plain = Evidence(
            "syllabus", "CS101", "2026-fall", "v2", "sec3", "期末成绩占总成绩的40%。"
        )
        paraphrased = replace(
            plain, locator="sec9", quote="期末考试在总评中占比为百分之五十。"
        )
        _, model = model_reply()

        result = run(self.plan, (plain, paraphrased), model=model)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].refs, (plain.ref, paraphrased.ref))
        self.assertIn("百分之五十", result[0].text)

    def test_three_way_conflict_keeps_every_side(self):
        third = replace(self.second, locator="sec10", quote="期末成绩占总成绩的60%。")
        _, model = model_reply()

        result = run(self.plan, (self.first, self.second, third), model=model)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].refs, (self.first.ref, self.second.ref, third.ref))
        for value in ("40%", "50%", "60%"):
            self.assertIn(value, result[0].text)
        self.assertIn("以老师课堂通知为准", result[0].text)

    def test_listing_both_sides_still_yields_one_conflict_not_two_one_sided_claims(self):
        _, model = model_reply((self.first.quote, ()), (self.second.quote, ()))

        self.assertEqual(run(self.plan, (self.first, self.second), model=model), (self.expected,))

    def test_only_conflicting_sentence_of_multi_sentence_evidence_is_suppressed(self):
        first = replace(
            self.first, quote="期末成绩占总成绩的40%。考试为闭卷。"
        )
        _, model = model_reply(("考试为闭卷。", ()), (first.quote, ()))

        result = run(self.plan, (first, self.second), model=model)

        self.assertEqual(len(result), 2)
        self.assertEqual(result[0].refs, (first.ref, self.second.ref))
        self.assertIn("40%", result[0].text)
        self.assertIn("50%", result[0].text)
        self.assertEqual(result[1], Claim("考试为闭卷。", (first.ref,)))

    def test_different_versions_are_not_treated_as_same_version_conflict(self):
        old = replace(
            self.first, version="v1", locator="sec3", quote="期末成绩占总成绩的60%。"
        )

        self.assertEqual(run(self.plan, (self.first, old), model=lambda _prompt: ""), ())

    def test_weight_wording_with_copula_aligns_with_plain_weight_phrasing(self):
        weighted = replace(self.first, quote="期末成绩权重为40%。")
        _, model = model_reply()

        result = run(self.plan, (weighted, self.second), model=model)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].refs, (weighted.ref, self.second.ref))
        self.assertIn("权重为40%", result[0].text)
        self.assertIn("50%", result[0].text)

    def test_chinese_numeric_conflict_distinguishes_different_large_values(self):
        plain = replace(self.first, quote="期末成绩占总成绩的30004%。")
        chinese = replace(
            self.second, quote="期末成绩占总成绩的百分之三万零三。"
        )

        result = run(self.plan, (plain, chinese), model=lambda _prompt: "")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].refs, (plain.ref, chinese.ref))
        self.assertIn("30004%", result[0].text)
        self.assertIn("百分之三万零三", result[0].text)

    def test_equal_chinese_and_digit_percent_do_not_become_conflict(self):
        plain = replace(self.first, quote="期末成绩占总成绩的30003%。")
        chinese = replace(
            self.second, quote="期末成绩占总成绩的百分之三万零三。"
        )

        self.assertEqual(
            run(self.plan, (plain, chinese), model=lambda _prompt: ""), ()
        )
        _, model = model_reply((plain.quote, ()), (chinese.quote, ()))
        self.assertEqual(
            run(self.plan, (plain, chinese), model=model),
            (
                Claim(plain.quote, (plain.ref,)),
                Claim(chinese.quote, (chinese.ref,)),
            ),
        )

    def test_different_numbered_items_are_not_a_numeric_conflict(self):
        lab_one = replace(
            self.first, locator="sec11", quote="实验1占总成绩的10%。"
        )
        lab_two = replace(
            self.first, locator="sec12", quote="实验2占总成绩的20%。"
        )
        _, model = model_reply((lab_one.quote, ()), (lab_two.quote, ()))

        result = run(self.plan, (lab_one, lab_two), model=model)

        self.assertEqual(
            result,
            (
                Claim(lab_one.quote, (lab_one.ref,)),
                Claim(lab_two.quote, (lab_two.ref,)),
            ),
        )

    def test_same_numbered_item_with_different_values_is_still_a_conflict(self):
        first = replace(
            self.first, locator="sec11", quote="实验1占总成绩的10%。"
        )
        second = replace(
            self.second, locator="sec12", quote="实验1占总成绩的15%。"
        )

        plan = Plan("lookup", ("实验", "占比"), ("syllabus",))
        result = run(plan, (first, second), model=lambda _prompt: "")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].refs, (first.ref, second.ref))
        self.assertIn("10%", result[0].text)
        self.assertIn("15%", result[0].text)

    def test_different_page_references_are_not_a_numeric_conflict(self):
        plan = Plan("lookup", ("复习",), ("slides",))
        page_twelve = Evidence(
            "slides", "CS101", "2026-fall", "v1", "p12", "本周复习重点见第12页。"
        )
        page_fifteen = Evidence(
            "slides", "CS101", "2026-fall", "v1", "p15", "本周复习重点见第15页。"
        )
        _, model = model_reply((page_twelve.quote, ()), (page_fifteen.quote, ()))

        result = run(plan, (page_twelve, page_fifteen), model=model)

        self.assertEqual(
            result,
            (
                Claim(page_twelve.quote, (page_twelve.ref,)),
                Claim(page_fifteen.quote, (page_fifteen.ref,)),
            ),
        )

    def test_exam_room_numbers_are_identifiers_not_conflicting_values(self):
        room_one = replace(
            self.first, locator="sec13", quote="1号考场可容纳30人。"
        )
        room_two = replace(
            self.first, locator="sec14", quote="2号考场可容纳40人。"
        )
        _, model = model_reply((room_one.quote, ()), (room_two.quote, ()))

        result = run(self.plan, (room_one, room_two), model=model)

        self.assertEqual(
            result,
            (
                Claim(room_one.quote, (room_one.ref,)),
                Claim(room_two.quote, (room_two.ref,)),
            ),
        )

    def test_equivalent_weight_phrasings_mixed_with_plain_wording_still_conflict(self):
        second = replace(self.second, locator="sec7")
        variants = (
            "期末成绩占总分的40%。",
            "期末成绩占总分的比例为40%。",
            "期末考试成绩按40%计入总评。",
            "期末考试成绩以40%的比例计入总成绩。",
            "期末考试成绩计入总评的比例为40%。",
        )
        for quote in variants:
            with self.subTest(quote=quote):
                first = replace(self.first, locator="sec3", quote=quote)
                _, model = model_reply((quote, (first.ref,)))
                result = run(self.plan, (first, second), model=model)
                self.assertEqual(len(result), 1)
                self.assertEqual(result[0].refs, (first.ref, second.ref))
                self.assertIn("40%", result[0].text)
                self.assertIn("50%", result[0].text)
                self.assertIn("以老师课堂通知为准", result[0].text)

    def test_conflict_notice_preserves_balanced_inner_quotes_and_parentheses(self):
        pairs = (
            ("“40%”", "“50%”"),
            ("（40%）", "（50%）"),
        )
        for first_value, second_value in pairs:
            with self.subTest(first=first_value, second=second_value):
                first = replace(
                    self.first,
                    quote=f"期末成绩占总成绩的{first_value}。",
                )
                second = replace(
                    self.second,
                    quote=f"期末成绩占总成绩的{second_value}。",
                )
                result = run(self.plan, (first, second), model=lambda _prompt: "")
                self.assertEqual(len(result), 1)
                notice = result[0].text
                if first_value.startswith("“"):
                    self.assertIn(f"「期末成绩占总成绩的{first_value}」", notice)
                    self.assertIn(f"「期末成绩占总成绩的{second_value}」", notice)
                else:
                    self.assertIn(f"“期末成绩占总成绩的{first_value}”", notice)
                    self.assertIn(f"“期末成绩占总成绩的{second_value}”", notice)
                self.assertEqual(notice.count("“"), notice.count("”"))
                self.assertIn("以老师课堂通知为准", notice)

    def test_conflict_notice_strips_terminal_punctuation_inside_trailing_quote(self):
        first = replace(
            self.first, quote="通知写“期末成绩占总成绩的40%。”"
        )
        second = replace(
            self.second, quote="通知写“期末成绩占总成绩的50%。”"
        )

        result = run(self.plan, (first, second), model=lambda _prompt: "")

        self.assertEqual(len(result), 1)
        notice = result[0].text
        self.assertEqual(notice.count("。"), 1)
        self.assertIn("一处写「通知写“期末成绩占总成绩的40%”」", notice)
        self.assertIn("另一处写「通知写“期末成绩占总成绩的50%”」", notice)
        self.assertEqual(notice.count("“"), notice.count("”"))
        self.assertEqual(notice.count("「"), notice.count("」"))
        self.assertTrue(notice.endswith("请以老师课堂通知为准。"))

    def test_workflow_keywords_do_not_emit_unrelated_weight_conflict(self):
        plan = Plan("lookup", ("复习",), ("syllabus", "slides"))
        slide = Evidence(
            "slides", "CS101", "2026-fall", "v1", "p12", "期末复习重点见第12页。"
        )
        _, model = model_reply((slide.quote, (slide.ref,)))

        self.assertEqual(
            run(plan, (self.first, self.second, slide), model=model),
            (Claim(slide.quote, (slide.ref,)),),
        )
        self.assertEqual(
            run(plan, (self.first, self.second, slide), model=lambda _prompt: ""),
            (),
        )

    def test_valid_model_selection_takes_precedence_over_broad_keywords(self):
        plan = Plan("lookup", ("期末", "复习"), ("syllabus", "slides"))
        slide = Evidence(
            "slides", "CS101", "2026-fall", "v1", "p12", "期末复习重点见第12页。"
        )
        reply = json.dumps({"selected": ["S3"]}, ensure_ascii=False)

        self.assertEqual(
            run(plan, (self.first, self.second, slide), model=lambda _prompt: reply),
            (Claim(slide.quote, (slide.ref,)),),
        )

    def test_precise_conflict_keyword_still_checks_unselected_conflict(self):
        plan = Plan("lookup", ("期末", "占比"), ("syllabus",))
        unrelated = replace(
            self.first, locator="sec4", quote="平时作业共需提交12次。"
        )
        reply = json.dumps({"selected": ["S3"]}, ensure_ascii=False)

        result = run(
            plan, (self.first, self.second, unrelated), model=lambda _prompt: reply
        )

        self.assertEqual(result[0], self.expected)
        self.assertEqual(result[1], Claim(unrelated.quote, (unrelated.ref,)))

    def test_dimension_keyword_requires_matching_theme_for_unselected_conflict(self):
        plan = Plan("lookup", ("占比", "复习"), ("syllabus", "slides"))
        lab_ten = replace(
            self.first, locator="sec11", quote="实验1占总成绩的10%。"
        )
        lab_fifteen = replace(
            self.second, locator="sec12", quote="实验1占总成绩的15%。"
        )
        slide = Evidence(
            "slides", "CS101", "2026-fall", "v1", "p12", "期末复习重点见第12页。"
        )
        reply = json.dumps({"selected": ["S3"]}, ensure_ascii=False)

        result = run(
            plan, (lab_ten, lab_fifteen, slide), model=lambda _prompt: reply
        )

        self.assertEqual(result, (Claim(slide.quote, (slide.ref,)),))

    def test_broad_keywords_alone_do_not_emit_conflict_without_model_selection(self):
        plan = Plan("lookup", ("期末", "复习"), ("syllabus",))
        unrelated = replace(
            self.first, locator="sec4", quote="平时作业共需提交12次。"
        )
        _, silent = model_reply()

        self.assertEqual(
            run(plan, (self.first, self.second, unrelated), model=silent), ()
        )

    def test_keyword_fallback_understands_weight_synonyms_when_model_empty(self):
        plan = Plan("lookup", ("比重",), ("syllabus",))
        first = replace(self.first, quote="期末占总成绩的40%。")
        second = replace(self.second, quote="期末成绩占比50%。")

        result = run(plan, (first, second), model=lambda _prompt: "")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].refs, (first.ref, second.ref))
        self.assertIn("40%", result[0].text)
        self.assertIn("50%", result[0].text)
        self.assertIn("以老师课堂通知为准", result[0].text)

    def test_keyword_matching_one_conflict_side_still_keeps_both_references(self):
        plan = Plan("lookup", ("占总成绩",), ("syllabus",))
        second = replace(self.first, locator="sec7", quote="期末占50%。")

        result = run(
            plan, (self.first, second), model=lambda _prompt: ""
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].refs, (self.first.ref, second.ref))
        self.assertIn("期末成绩占总成绩的40%", result[0].text)
        self.assertIn("期末占50%", result[0].text)
        self.assertIn("以老师课堂通知为准", result[0].text)

    def test_selector_chosen_conflict_unit_scopes_notice_without_keyword_match(self):
        plan = Plan("lookup", ("比重",), ("syllabus",))
        reply = json.dumps({"selected": ["S1"]}, ensure_ascii=False)

        result = run(
            plan, (self.first, self.second), model=lambda _prompt: reply
        )

        self.assertEqual(result, (self.expected,))

    def test_selector_for_unrelated_topic_does_not_emit_weight_conflict(self):
        plan = Plan("lookup", ("复习",), ("syllabus", "slides"))
        slide = Evidence(
            "slides", "CS101", "2026-fall", "v1", "p12", "期末复习重点见第12页。"
        )
        reply = json.dumps({"selected": ["S3"]}, ensure_ascii=False)

        self.assertEqual(
            run(plan, (self.first, self.second, slide), model=lambda _prompt: reply),
            (Claim(slide.quote, (slide.ref,)),),
        )

    def test_different_full_deadlines_in_same_version_conflict(self):
        first = replace(
            self.first, quote="作业截止时间为2026-09-01。"
        )
        second = replace(
            self.second, quote="作业截止时间为2026-09-08。"
        )

        plan = Plan("lookup", ("截止时间",), ("syllabus",))
        result = run(plan, (first, second), model=lambda _prompt: "")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].refs, (first.ref, second.ref))
        self.assertIn("2026-09-01", result[0].text)
        self.assertIn("2026-09-08", result[0].text)
        self.assertIn("以老师课堂通知为准", result[0].text)

    def test_equal_deadlines_in_chinese_and_iso_form_are_not_a_conflict(self):
        first = replace(self.first, quote="作业截止时间为2026-09-01。")
        second = replace(
            self.second, quote="作业截止时间为2026年9月1日。"
        )

        self.assertEqual(
            run(self.plan, (first, second), model=lambda _prompt: ""), ()
        )

    def test_open_book_and_closed_book_rules_in_same_version_conflict(self):
        first = replace(self.first, quote="期末考试为开卷。")
        second = replace(self.second, quote="期末考试为闭卷。")
        plan = Plan("lookup", ("考试形式",), ("syllabus",))

        result = run(plan, (first, second), model=lambda _prompt: "")

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].refs, (first.ref, second.ref))
        self.assertIn("开卷", result[0].text)
        self.assertIn("闭卷", result[0].text)
        self.assertIn("以老师课堂通知为准", result[0].text)

    def test_compatible_open_book_wordings_are_not_false_conflicts(self):
        plan = Plan("lookup", ("考试",), ("syllabus",))
        pairs = (
            ("期末考试不是闭卷。", "期末考试是开卷。"),
            ("开卷考试允许携带教材。", "闭卷考试允许携带教材。"),
            ("期末考试可以是开卷。", "期末考试可以是闭卷。"),
        )
        for left, right in pairs:
            with self.subTest(left=left, right=right):
                first = replace(self.first, quote=left)
                second = replace(self.second, quote=right)
                self.assertEqual(
                    run(plan, (first, second), model=lambda _prompt: ""), ()
                )

    def test_one_evidence_sentence_cannot_form_both_sides_of_a_conflict(self):
        evidence = replace(
            self.first, quote="考试不是闭卷，考试是开卷。"
        )
        plan = Plan("lookup", ("考试",), ("syllabus",))

        self.assertEqual(
            run(plan, (evidence,), model=lambda _prompt: ""), ()
        )

    def test_supported_datetime_forms_normalize_and_compare_as_whole_values(self):
        plan = Plan("lookup", ("截止时间",), ("syllabus",))
        iso_minute = replace(self.first, quote="考试截止时间为2026-09-01T23:59。")
        chinese_minute = replace(
            self.second, quote="考试截止时间为2026年9月1日23时59分。"
        )
        self.assertEqual(
            run(plan, (iso_minute, chinese_minute), model=lambda _prompt: ""), ()
        )

        earlier = replace(self.second, quote="考试截止时间为2026-09-01T23:58。")
        result = run(plan, (iso_minute, earlier), model=lambda _prompt: "")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].refs, (iso_minute.ref, earlier.ref))
        self.assertIn("23:59", result[0].text)
        self.assertIn("23:58", result[0].text)

    def test_chinese_date_with_colon_time_aligns_with_iso_datetime(self):
        plan = Plan("lookup", ("截止时间",), ("syllabus",))
        chinese = replace(
            self.first, quote="考试截止时间为2026年9月1日23:59。"
        )
        iso = replace(self.second, quote="考试截止时间为2026-09-01T23:59。")
        self.assertEqual(
            run(plan, (chinese, iso), model=lambda _prompt: ""), ()
        )

        earlier = replace(self.second, quote="考试截止时间为2026-09-01T23:58。")
        result = run(plan, (chinese, earlier), model=lambda _prompt: "")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].refs, (chinese.ref, earlier.ref))
        self.assertIn("23:59", result[0].text)
        self.assertIn("23:58", result[0].text)


class PresentationTests(unittest.TestCase):
    def setUp(self):
        self.evidence = Evidence(
            "syllabus", "CS101", "2026-fall", "v2", "sec3", "期末成绩占总成绩的40%。"
        )
        self.claim = Claim(self.evidence.quote, (self.evidence.ref,))

    def test_display_puts_inline_citations_and_source_quotes(self):
        rendered = render_answer((self.claim, self.claim), (self.evidence,))

        self.assertEqual(
            rendered,
            "期末成绩占总成绩的40%。[CS101/2026-fall/syllabus/v2#sec3]\n"
            "期末成绩占总成绩的40%。[CS101/2026-fall/syllabus/v2#sec3]\n\n"
            "出处原文：\n"
            "- [CS101/2026-fall/syllabus/v2#sec3] 期末成绩占总成绩的40%。",
        )

    def test_empty_claims_display_not_found_message(self):
        self.assertEqual(
            render_answer((), (self.evidence,)),
            "本学期课程资料中未查到相关内容，请向助教确认。",
        )


class DemoTests(unittest.TestCase):
    def test_offline_demo_shows_verified_answer_conflict_and_rejected_cases(self):
        root = Path(__file__).resolve().parents[1]
        completed = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "assistant.answer.demo"],
            cwd=root,
            capture_output=True,
            encoding="utf-8",
            timeout=20,
            check=False,
        )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        output = completed.stdout
        self.assertIn("【示例一：带引用的已核验回答】", output)
        self.assertIn("问：期末怎么算分，复习哪几页？", output)
        self.assertIn(
            "期末成绩占总成绩的40%。[CS101/2026-fall/syllabus/v2#sec3]", output
        )
        self.assertIn(
            "期末复习重点见第12页。[CS101/2026-fall/slides/v1#p12]", output
        )
        self.assertNotIn("60%", output.split("【示例二")[0])
        self.assertNotIn("取消期末考试", output.split("【示例二")[0])
        self.assertNotIn("#fake", output.split("【示例二")[0])
        self.assertIn("【示例二：同版冲突保留双方引用】", output)
        self.assertIn("以老师课堂通知为准", output)
        self.assertIn(
            "同一版本的课程资料存在冲突：一处写“期末成绩占总成绩的40%”，"
            "另一处写“期末成绩占总成绩的50%”，请以老师课堂通知为准。"
            "[CS101/2026-fall/syllabus/v2#sec3]"
            "[CS101/2026-fall/syllabus/v2#sec9]",
            output,
        )
        self.assertIn("【示例三：全部结论失效】", output)
        self.assertIn("run(...) = ()", output)
        self.assertIn("本学期课程资料中未查到相关内容，请向助教确认。", output)


if __name__ == "__main__":
    unittest.main()
