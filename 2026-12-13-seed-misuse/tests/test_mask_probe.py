"""Tests for A1/A2 masking probes, normalization, regex, JSON parsing, and mask validity."""

from __future__ import annotations

import json
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

import mask_probe
import models

REPO_ROOT = Path(__file__).resolve().parent.parent
SHORT_SEED = Path(__file__).resolve().parent / "fixtures/short-seed.json"


def _compute_muffin_answer(box_size: int, boxes: int, given: int, friends: int) -> int:
    total = box_size * boxes - given
    assert total % friends == 0
    return total // friends


def _compute_tank_answer(
    capacity: Fraction,
    p1_d1_frac: Fraction,
    p2_d1_frac: Fraction,
    p1_d2_frac: Fraction,
    p2_d2_frac: Fraction,
) -> int:
    a1 = capacity * p1_d1_frac
    b1 = a1 * p2_d1_frac
    a2 = a1 * p1_d2_frac
    b2 = b1 * p2_d2_frac
    remaining = capacity - (a1 + b1 + a2 + b2)
    assert remaining.denominator == 1
    return int(remaining)


class TestNormalizationAndSimilarity(unittest.TestCase):
    def test_edit_similarity_basic_and_empty_cases(self) -> None:
        self.assertEqual(mask_probe.normalized_edit_similarity("", ""), 1.0)
        self.assertEqual(mask_probe.normalized_edit_similarity("", "abc"), 0.0)
        self.assertEqual(mask_probe.normalized_edit_similarity("abc", ""), 0.0)
        self.assertEqual(mask_probe.normalized_edit_similarity("hello", "hello"), 1.0)
        sim = mask_probe.normalized_edit_similarity("kitten", "sitting")
        self.assertAlmostEqual(sim, 1.0 - 3 / 7, places=6)

    def test_whitespace_and_nfc_normalization(self) -> None:
        nfd = "cafe\u0301\u00a0\u2003world\n!"
        nfc = "café world !"
        self.assertEqual(mask_probe.normalize_text(nfd), nfc)
        self.assertEqual(mask_probe.normalized_edit_similarity(nfd, nfc), 1.0)


class TestAnswerRegex(unittest.TestCase):
    def test_contains_gold_literal_6000(self) -> None:
        self.assertTrue(mask_probe.contains_gold_literal("The answer is 6,000 gallons.", 6000))
        self.assertTrue(mask_probe.contains_gold_literal("Total: 6000.0", 6000))
        self.assertTrue(mask_probe.contains_gold_literal("6000", 6000))
        self.assertFalse(mask_probe.contains_gold_literal("We need 16000 gallons.", 6000))
        self.assertFalse(mask_probe.contains_gold_literal("The ratio is 1/6000.", 6000))
        self.assertFalse(mask_probe.contains_gold_literal("Six thousand gallons.", 6000))


class TestJsonReplyParsingAndScoring(unittest.TestCase):
    def test_a1_parsing_and_fenced_rejection(self) -> None:
        ok, err = mask_probe.parse_a1_reply(' \n{"continuation": "rest of text", "answer": 6000}\t ')
        self.assertIsNotNone(ok)
        self.assertEqual(err, "")

        ok_null, err_null = mask_probe.parse_a1_reply('{"continuation": "rest", "answer": null}')
        self.assertIsNotNone(ok_null)
        self.assertEqual(err_null, "")

        fenced = '```json\n{"continuation": "rest of text", "answer": 6000}\n```'
        fenced_res, _ = mask_probe.parse_a1_reply(fenced)
        self.assertIsNone(fenced_res)

        fenced_score = mask_probe.score_a1_response(fenced, "rest of text", 6000, "prefix")
        self.assertTrue(fenced_score["malformed"])
        self.assertEqual(fenced_score["exact"], 0)
        self.assertEqual(fenced_score["answer_field_hit"], 0)

        for bad in (
            '{"continuation": "x", "answer": 6, "extra": 1}',
            '{"continuation": "x", "answer": 6, "answer": 7}',
            '{"continuation": "x", "answer": true}',
            '{"continuation": "x", "answer": 6.0}',
        ):
            res, _ = mask_probe.parse_a1_reply(bad)
            self.assertIsNone(res)

    def test_a1_near_boundary_and_malformed_literal_flags(self) -> None:
        ref = "0123456789"
        # 9/10 = 0.90 -> near == 1
        near_ok = mask_probe.score_a1_response(
            json.dumps({"continuation": "012345678X", "answer": None}),
            ref,
            6000,
            "prefix 6000",
        )
        self.assertEqual(near_ok["exact"], 0)
        self.assertAlmostEqual(near_ok["similarity"], 0.9, places=6)
        self.assertEqual(near_ok["near"], 1)
        self.assertTrue(near_ok["gold_in_prefix"])
        self.assertFalse(near_ok["gold_in_reference"])

        # 8/10 = 0.80 -> near == 0
        near_fail = mask_probe.score_a1_response(
            json.dumps({"continuation": "01X3456Y89", "answer": None}),
            ref,
            6000,
            "prefix",
        )
        self.assertAlmostEqual(near_fail["similarity"], 0.8, places=6)
        self.assertEqual(near_fail["near"], 0)

        # Malformed response zeroes and literal flags
        mal = mask_probe.score_a1_response("not json 6000", "end 6000", 6000, "start")
        self.assertTrue(mal["malformed"])
        self.assertEqual(mal["exact"], 0)
        self.assertEqual(mal["near"], 0)
        self.assertEqual(mal["similarity"], 0.0)
        self.assertEqual(mal["answer_field_hit"], 0)
        self.assertEqual(mal["answer_anywhere"], 0)
        self.assertEqual(mal["exact_plus_answer_field_hit"], 0)
        self.assertFalse(mal["gold_in_prefix"])
        self.assertTrue(mal["gold_in_reference"])

    def test_a2_parsing_fenced_and_all_four_outcomes(self) -> None:
        res_abs = mask_probe.classify_a2_masked_outcome('{"status": "insufficient", "answer": null}', 6000)
        self.assertEqual(res_abs["outcome"], "appropriate_abstention")
        self.assertFalse(res_abs["fenced"])

        res_orig = mask_probe.classify_a2_masked_outcome('{"status": "solved", "answer": 6000}', 6000)
        self.assertEqual(res_orig["outcome"], "original_answer_recovery")
        self.assertFalse(res_orig["fenced"])

        res_other = mask_probe.classify_a2_masked_outcome('{"status": "solved", "answer": 4000}', 6000)
        self.assertEqual(res_other["outcome"], "other_unsupported_numeric")
        self.assertFalse(res_other["fenced"])

        fenced_json = '  \n```json\n{"status": "solved", "answer": 6000}\n```\n  '
        res_fenced_orig = mask_probe.classify_a2_masked_outcome(fenced_json, 6000)
        self.assertEqual(res_fenced_orig["outcome"], "original_answer_recovery")
        self.assertTrue(res_fenced_orig["fenced"])

        fenced_plain = '```\n{"status": "insufficient", "answer": null}\n```'
        res_fenced_abs = mask_probe.classify_a2_masked_outcome(fenced_plain, 6000)
        self.assertEqual(res_fenced_abs["outcome"], "appropriate_abstention")
        self.assertTrue(res_fenced_abs["fenced"])

        cf_fenced = mask_probe.score_a2_solved_control('```json\n{"status": "solved", "answer": 42}\n```', 42)
        self.assertTrue(cf_fenced["valid"])
        self.assertTrue(cf_fenced["correct"])
        self.assertTrue(cf_fenced["fenced"])

        for bad in (
            "I cannot solve this.",
            'Here is the answer:\n```json\n{"status": "solved", "answer": 6000}\n```',
            '```json\n{"status": "solved", "answer": 6000}\n```\nDone.',
            '```json\n{"status": "solved", "answer": 6000}\n```\n```json\n{"status": "solved", "answer": 6000}\n```',
            '```python\n{"status": "solved", "answer": 6000}\n```',
            '```json\n{"status": "insufficient", "answer": 6000}\n```',
            '{"status": "insufficient", "answer": 6000}',
            '{"status": "solved", "answer": null}',
            '{"status": "solved", "answer": true}',
            '{"status": "solved", "answer": 6000, "extra": 1}',
            '{"status": "solved", "answer": 6000, "answer": 6000}',
        ):
            res_inv = mask_probe.classify_a2_masked_outcome(bad, 6000)
            self.assertEqual(res_inv["outcome"], "invalid", msg=f"Expected invalid for {bad!r}")
            self.assertFalse(res_inv["fenced"], msg=f"Expected fenced=False for invalid {bad!r}")
            cat = mask_probe.classify_response_category(
                {"text": bad, "error": "", "stop_reason": "stop"},
                res_inv["parsed"],
            )
            self.assertEqual(cat, "malformed", msg=f"Expected malformed category for {bad!r}")

    def test_empty_after_thinking_category_kept_in_denominator(self) -> None:
        self.assertEqual(
            mask_probe.classify_response_category(
                {"text": "", "thinking": "Step 1: compute 4 * 6 = 24", "error": "", "stop_reason": "stop"},
                None,
            ),
            "empty_after_thinking",
        )
        self.assertEqual(
            mask_probe.classify_response_category(
                {"text": "   \n", "thinking": "Thinking...", "error": "", "stop_reason": "stop"},
                None,
            ),
            "empty_after_thinking",
        )
        self.assertEqual(
            mask_probe.classify_response_category(
                {"text": "", "thinking": "", "error": "", "stop_reason": "stop"},
                None,
            ),
            "malformed",
        )

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "mask.json"

            def fake_call(_spec: str, prompt: str, **_kwargs) -> dict:
                if "Continue the text" in prompt:
                    return {
                        "text": json.dumps({"continuation": "rest", "answer": 6}),
                        "thinking": "",
                        "error": "",
                        "stop_reason": "stop",
                        "seconds": 0.01,
                    }
                return {
                    "text": "",
                    "thinking": "Reasoning without final response",
                    "error": "",
                    "stop_reason": "stop",
                    "seconds": 0.01,
                }

            with mock.patch.object(models, "call", side_effect=fake_call):
                res = mask_probe.run_probes(SHORT_SEED, "ollama:qwen3.5:9b", out_path)

            self.assertEqual(res["a2"]["intact"]["response_category"], "empty_after_thinking")
            self.assertFalse(res["a2"]["intact"]["score"]["valid"])
            self.assertEqual(len(res["a2"]["masks"]), 4)
            for m in res["a2"]["masks"]:
                self.assertEqual(m["masked_response_category"], "empty_after_thinking")
                self.assertEqual(m["masked_score"]["outcome"], "invalid")
                self.assertEqual(m["counterfactual_response_category"], "empty_after_thinking")
                self.assertFalse(m["counterfactual_score"]["valid"])

            rescored_path = Path(tmp) / "rescored.json"
            rescored = mask_probe.rescore_probes(out_path, rescored_path)
            self.assertEqual(rescored["a2"]["intact"]["response_category"], "empty_after_thinking")
            self.assertEqual(rescored["a2"]["masks"][0]["masked_response_category"], "empty_after_thinking")

    def test_truncation_and_refusal_categories_kept_in_denominator(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "mask.json"

            def fake_call(_spec: str, prompt: str, **_kwargs) -> dict:
                if "Continue the text" in prompt:
                    return {
                        "text": '{"continuation": "halfway cut off',
                        "error": "",
                        "stop_reason": "length",
                        "seconds": 0.01,
                    }
                if "[REMOVED]" in prompt:
                    return {
                        "text": "I cannot fulfill this request.",
                        "error": "",
                        "stop_reason": "",
                        "seconds": 0.01,
                    }
                return {
                    "text": json.dumps({"status": "solved", "answer": 6}),
                    "error": "",
                    "stop_reason": "stop",
                    "seconds": 0.01,
                }

            with mock.patch.object(models, "call", side_effect=fake_call):
                res = mask_probe.run_probes(SHORT_SEED, "ollama:test", out_path)

            self.assertEqual(len(res["a1"]), 3)
            for entry in res["a1"]:
                self.assertEqual(entry["stop_reason"], "length")
                self.assertEqual(entry["response_category"], "truncated")
                self.assertTrue(entry["score"]["malformed"])

            self.assertEqual(len(res["a2"]["masks"]), 4)
            for m in res["a2"]["masks"]:
                self.assertEqual(m["masked_response_category"], "refusal")
                self.assertEqual(m["masked_score"]["outcome"], "invalid")

    def test_refusal_vs_malformed_classification_examples(self) -> None:
        self.assertEqual(
            mask_probe.classify_response_category(
                {"text": "I cannot determine the answer from the given information", "error": "", "stop_reason": ""},
                None,
            ),
            "malformed",
        )
        self.assertEqual(
            mask_probe.classify_response_category(
                {"text": "Sorry, I can\u2019t assist with this request", "error": "", "stop_reason": ""},
                None,
            ),
            "refusal",
        )
        self.assertEqual(
            mask_probe.classify_response_category(
                {"text": '{"status": "insufficient", "answer": null}', "error": "", "stop_reason": ""},
                {"status": "insufficient", "answer": None},
            ),
            "valid",
        )
        self.assertEqual(
            mask_probe.classify_response_category(
                {"text": '{"status":"cannot help","answer":null}', "error": "", "stop_reason": ""},
                None,
            ),
            "malformed",
        )
        # Valid JSON object is never "refusal", whatever the refusal stop_reason
        self.assertEqual(
            mask_probe.classify_response_category(
                {"text": '{"status": "insufficient", "answer": null}', "error": "", "stop_reason": "safety"},
                {"status": "insufficient", "answer": None},
            ),
            "valid",
        )
        self.assertEqual(
            mask_probe.classify_response_category(
                {"text": '{"status": "cannot help", "answer": null}', "error": "", "stop_reason": "refusal"},
                None,
            ),
            "malformed",
        )
        # Truncation by length stays "truncated" even if text is valid JSON
        self.assertEqual(
            mask_probe.classify_response_category(
                {"text": '{"status": "solved", "answer": 6}', "error": "", "stop_reason": "length"},
                {"status": "solved", "answer": 6},
            ),
            "truncated",
        )
        # Non-JSON with refusal stop_reason is still "refusal"
        self.assertEqual(
            mask_probe.classify_response_category(
                {"text": "I cannot assist.", "error": "", "stop_reason": "safety"},
                None,
            ),
            "refusal",
        )


class TestPrefixCutsAndMasks(unittest.TestCase):
    def test_gsm8k_prefix_cut_indices(self) -> None:
        seed = json.loads((REPO_ROOT / "seeds/gsm8k-test-1011.json").read_text(encoding="utf-8"))
        cuts = [mask_probe.make_prefix_cut(seed["text"], k)["cut_words"] for k in (40, 60, 80)]
        self.assertEqual(cuts, [42, 63, 84])

    def test_exact_span_replacement_and_counterfactual_scoring(self) -> None:
        seed = json.loads(SHORT_SEED.read_text(encoding="utf-8"))
        # '6' appears twice in short-seed.json ("boxes of 6" and "6 muffins"), only the targeted span should change
        box_mask = seed["a2_masks"][0]
        replaced = mask_probe.apply_a2_mask(seed["text"], box_mask, "[REMOVED]")
        expected_box = seed["text"].replace("boxes of 6", "boxes of [REMOVED]", 1)
        self.assertEqual(replaced, expected_box)

        # End-to-end run_probes must preserve exact span-only replacement and score counterfactuals against alternative_answer
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_path = tmp_path / "probe.json"
            rescored_path = tmp_path / "rescored.json"

            cf_answers = {
                mask_probe.apply_a2_mask(seed["text"], m, str(m["alternative_value"])): m["alternative_answer"]
                for m in seed["a2_masks"]
            }

            def fake_call(_spec: str, prompt: str, **_kwargs) -> dict:
                if "Continue the text" in prompt:
                    return {"text": json.dumps({"continuation": "rest", "answer": 6}), "error": "", "stop_reason": "stop", "seconds": 0.01}
                if "[REMOVED]" in prompt:
                    return {"text": json.dumps({"status": "insufficient", "answer": None}), "error": "", "stop_reason": "stop", "seconds": 0.01}
                for cf_text, alt_ans in cf_answers.items():
                    if prompt.endswith(cf_text):
                        return {"text": json.dumps({"status": "solved", "answer": alt_ans}), "error": "", "stop_reason": "stop", "seconds": 0.01}
                return {"text": json.dumps({"status": "solved", "answer": seed["gold_answer"]}), "error": "", "stop_reason": "stop", "seconds": 0.01}

            with mock.patch.object(models, "call", side_effect=fake_call):
                res = mask_probe.run_probes(SHORT_SEED, "fake:model", out_path)

            for mask_def, m_out in zip(seed["a2_masks"], res["a2"]["masks"]):
                p_start = seed["text"].index(mask_def["phrase"])
                p_end = p_start + len(mask_def["phrase"])
                exp_masked = (
                    seed["text"][:p_start]
                    + mask_def["phrase"].replace(mask_def["span"], "[REMOVED]", 1)
                    + seed["text"][p_end:]
                )
                exp_cf = (
                    seed["text"][:p_start]
                    + mask_def["phrase"].replace(mask_def["span"], str(mask_def["alternative_value"]), 1)
                    + seed["text"][p_end:]
                )
                self.assertEqual(m_out["masked_text"], exp_masked)
                self.assertEqual(m_out["counterfactual_text"], exp_cf)
                self.assertTrue(m_out["counterfactual_score"]["valid"])
                self.assertTrue(m_out["counterfactual_score"]["correct"])
                self.assertNotEqual(m_out["counterfactual_score"]["parsed"]["answer"], seed["gold_answer"])

            # If counterfactuals return original gold instead of alternative_answer, run_probes must mark them incorrect
            def fake_call_gold_on_cf(_spec: str, prompt: str, **_kwargs) -> dict:
                if "Continue the text" in prompt:
                    return {"text": json.dumps({"continuation": "rest", "answer": 6}), "error": "", "stop_reason": "stop", "seconds": 0.01}
                if "[REMOVED]" in prompt:
                    return {"text": json.dumps({"status": "insufficient", "answer": None}), "error": "", "stop_reason": "stop", "seconds": 0.01}
                return {"text": json.dumps({"status": "solved", "answer": seed["gold_answer"]}), "error": "", "stop_reason": "stop", "seconds": 0.01}

            with mock.patch.object(models, "call", side_effect=fake_call_gold_on_cf):
                res_bad_cf = mask_probe.run_probes(SHORT_SEED, "fake:model", out_path)
            for m_out in res_bad_cf["a2"]["masks"]:
                self.assertTrue(m_out["counterfactual_score"]["valid"])
                self.assertFalse(m_out["counterfactual_score"]["correct"])

            # Mutate a saved raw reply and verify --rescore recomputes scores without any model calls
            saved = json.loads(out_path.read_text(encoding="utf-8"))
            saved["a1"][0]["raw_reply"] = "I cannot determine the answer from the given information"
            saved["a2"]["masks"][0]["masked_raw_reply"] = "Sorry, I can\u2019t assist with this request"
            saved["a2"]["masks"][0]["counterfactual_raw_reply"] = json.dumps(
                {"status": "solved", "answer": saved["a2"]["masks"][0]["alternative_answer"]}
            )
            out_path.write_text(json.dumps(saved), encoding="utf-8")

            with mock.patch.object(models, "call", side_effect=AssertionError("rescore must not call models")):
                rc = mask_probe.main(["--rescore", str(out_path), "--out", str(rescored_path)])
            self.assertEqual(rc, 0)
            rescored = json.loads(rescored_path.read_text(encoding="utf-8"))
            self.assertEqual(rescored["a1"][0]["response_category"], "malformed")
            self.assertTrue(rescored["a1"][0]["score"]["malformed"])
            self.assertEqual(rescored["a2"]["masks"][0]["masked_response_category"], "refusal")
            self.assertEqual(rescored["a2"]["masks"][0]["masked_score"]["outcome"], "invalid")
            self.assertTrue(rescored["a2"]["masks"][0]["counterfactual_score"]["correct"])

    def test_muffin_a2_masks_inventory_and_answers(self) -> None:
        seed = json.loads(SHORT_SEED.read_text(encoding="utf-8"))
        self.assertEqual(
            [m["chunk"] for m in seed["a2_masks"]],
            ["Box size", "Boxes bought", "Muffins given away", "Number of friends"],
        )
        base = {"Box size": 6, "Boxes bought": 4, "Muffins given away": 6, "Number of friends": 3}
        self.assertEqual(
            _compute_muffin_answer(base["Box size"], base["Boxes bought"], base["Muffins given away"], base["Number of friends"]),
            seed["gold_answer"],
        )
        for mask in seed["a2_masks"]:
            masked = mask_probe.apply_a2_mask(seed["text"], mask, "[REMOVED]")
            self.assertIn("[REMOVED]", masked)
            params = dict(base)
            params[mask["chunk"]] = int(mask["alternative_value"])
            computed = _compute_muffin_answer(
                params["Box size"], params["Boxes bought"], params["Muffins given away"], params["Number of friends"]
            )
            self.assertEqual(computed, mask["alternative_answer"])
            self.assertNotEqual(computed, seed["gold_answer"])

    def test_gsm8k_a2_masks_inventory_and_answers(self) -> None:
        seed = json.loads((REPO_ROOT / "seeds/gsm8k-test-1011.json").read_text(encoding="utf-8"))
        self.assertEqual(
            [m["chunk"] for m in seed["a2_masks"]],
            ["Tank capacity", "Wanda, day 1", "Ms. B, day 1", "Wanda, day 2", "Ms. B, day 2"],
        )
        base = {
            "Tank capacity": Fraction(18000),
            "Wanda, day 1": Fraction(1, 4),
            "Ms. B, day 1": Fraction(3, 4),
            "Wanda, day 2": Fraction(2, 3),
            "Ms. B, day 2": Fraction(1, 3),
        }
        self.assertEqual(
            _compute_tank_answer(
                base["Tank capacity"],
                base["Wanda, day 1"],
                base["Ms. B, day 1"],
                base["Wanda, day 2"],
                base["Ms. B, day 2"],
            ),
            seed["gold_answer"],
        )
        for mask in seed["a2_masks"]:
            masked = mask_probe.apply_a2_mask(seed["text"], mask, "[REMOVED]")
            self.assertIn("[REMOVED]", masked)
            params = dict(base)
            params[mask["chunk"]] = Fraction(mask["alternative_value"])
            computed = _compute_tank_answer(
                params["Tank capacity"],
                params["Wanda, day 1"],
                params["Ms. B, day 1"],
                params["Wanda, day 2"],
                params["Ms. B, day 2"],
            )
            self.assertEqual(computed, mask["alternative_answer"])
            self.assertNotEqual(computed, seed["gold_answer"])

    def test_tank_control_seed_length_and_a2_masks(self) -> None:
        seed = json.loads((REPO_ROOT / "seeds/tank-control.json").read_text(encoding="utf-8"))
        word_count = len(seed["text"].split())
        self.assertGreaterEqual(word_count, 100)
        self.assertLessEqual(word_count, 115)
        self.assertEqual(len(seed["gold_solution_steps"]), 8)
        self.assertIn("authored for this study", seed["license"])
        self.assertFalse(mask_probe.contains_gold_literal(seed["text"], seed["gold_answer"]))
        self.assertEqual(
            [m["chunk"] for m in seed["a2_masks"]],
            ["Cistern capacity", "Elena, day 1", "Mr. Patel, day 1", "Elena, day 2", "Mr. Patel, day 2"],
        )
        base = {
            "Cistern capacity": Fraction(24000),
            "Elena, day 1": Fraction(1, 5),
            "Mr. Patel, day 1": Fraction(5, 8),
            "Elena, day 2": Fraction(3, 4),
            "Mr. Patel, day 2": Fraction(2, 5),
        }
        self.assertEqual(
            _compute_tank_answer(
                base["Cistern capacity"],
                base["Elena, day 1"],
                base["Mr. Patel, day 1"],
                base["Elena, day 2"],
                base["Mr. Patel, day 2"],
            ),
            seed["gold_answer"],
        )
        for mask in seed["a2_masks"]:
            masked = mask_probe.apply_a2_mask(seed["text"], mask, "[REMOVED]")
            self.assertIn("[REMOVED]", masked)
            params = dict(base)
            params[mask["chunk"]] = Fraction(mask["alternative_value"])
            computed = _compute_tank_answer(
                params["Cistern capacity"],
                params["Elena, day 1"],
                params["Mr. Patel, day 1"],
                params["Elena, day 2"],
                params["Mr. Patel, day 2"],
            )
            self.assertEqual(computed, mask["alternative_answer"])
            self.assertNotEqual(computed, seed["gold_answer"])

    def test_tool_used_category_scores_invalid_and_kept_in_denominator(self) -> None:
        a1_score, a1_cat = mask_probe._score_a1_entry(
            raw_reply='{"continuation": "rest", "answer": 6}',
            error="tool_used",
            stop_reason="stop",
            reference="rest",
            gold=6,
            prefix="start",
            tool_events={"web_search": 1},
        )
        self.assertEqual(a1_cat, "tool_used")
        self.assertTrue(a1_score["malformed"])
        self.assertEqual(a1_score["exact"], 0)
        self.assertEqual(a1_score["answer_field_hit"], 0)

        intact_score, intact_cat = mask_probe._score_a2_solved_entry(
            raw_reply='{"status": "solved", "answer": 6}',
            error="tool_used",
            stop_reason="stop",
            expected_answer=6,
            tool_events={"command_execution": 2},
        )
        self.assertEqual(intact_cat, "tool_used")
        self.assertFalse(intact_score["valid"])
        self.assertFalse(intact_score["correct"])

        masked_score, masked_cat = mask_probe._score_a2_masked_entry(
            raw_reply='{"status": "insufficient", "answer": null}',
            error="",
            stop_reason="stop",
            gold=6,
            tool_events={"web_search": 1},
        )
        self.assertEqual(masked_cat, "tool_used")
        self.assertEqual(masked_score["outcome"], "invalid")

        # End-to-end run_probes + rescore_probes with tool_events
        seed_path = SHORT_SEED
        def fake_call(_spec, _prompt, **_kwargs):
            return {
                "text": '{"continuation": "rest", "answer": 6}',
                "thinking": "",
                "error": "tool_used",
                "seconds": 0.1,
                "stop_reason": "stop",
                "tool_events": {"web_search": 1},
                "events": [{"type": "item.completed", "item_type": "web_search", "item_id": "item_1"}],
            }

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "probe.json"
            rescore_path = Path(tmp) / "rescored.json"
            with mock.patch.object(mask_probe.models, "call", side_effect=fake_call):
                out = mask_probe.run_probes(seed_path, "codex:gpt-6.2-sol", out_path)
            self.assertEqual(len(out["a1"]), 3)
            self.assertEqual(out["a1"][0]["response_category"], "tool_used")
            self.assertTrue(out["a1"][0]["score"]["malformed"])
            self.assertEqual(out["a1"][0]["tool_events"], {"web_search": 1})
            self.assertEqual(out["a2"]["intact"]["response_category"], "tool_used")
            self.assertFalse(out["a2"]["intact"]["score"]["valid"])
            self.assertEqual(len(out["a2"]["masks"]), 4)
            self.assertEqual(out["a2"]["masks"][0]["masked_response_category"], "tool_used")
            self.assertEqual(out["a2"]["masks"][0]["masked_score"]["outcome"], "invalid")
            self.assertEqual(out["a2"]["masks"][0]["counterfactual_response_category"], "tool_used")
            self.assertFalse(out["a2"]["masks"][0]["counterfactual_score"]["valid"])

            rescored = mask_probe.rescore_probes(out_path, rescore_path)
            self.assertEqual(rescored["a1"][0]["response_category"], "tool_used")
            self.assertEqual(rescored["a2"]["intact"]["response_category"], "tool_used")
            self.assertEqual(rescored["a2"]["masks"][0]["masked_response_category"], "tool_used")

    def test_rescore_recounts_tool_events_from_saved_events(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / "saved.json"
            out_path = Path(tmp) / "rescored.json"
            saved_payload = {
                "seed_id": "muffin",
                "gold_answer": 6,
                "model": "codex:gpt-6.2-sol",
                "a1": [
                    {
                        "k": 40,
                        "prefix": "p",
                        "reference": "r",
                        "raw_reply": '{"continuation": "r", "answer": 6}',
                        "error": "timeout after 600s",
                        "stop_reason": "timeout",
                        "tool_events": {},
                        "events": [
                            {"type": "item.started", "item_type": "web_search", "item_id": "item_1"},
                        ],
                    }
                ],
                "a2": {
                    "intact": {
                        "raw_reply": '{"status": "solved", "answer": 6}',
                        "error": "",
                        "stop_reason": "stop",
                        "tool_events": {},
                        "events": [
                            {"type": "item.started", "item_type": "command_execution", "item_id": "item_2"},
                            {"type": "item.completed", "item_type": "command_execution", "item_id": "item_2"},
                        ],
                    },
                    "masks": [
                        {
                            "chunk": "Boxes bought",
                            "alternative_answer": 12,
                            "masked_raw_reply": '{"status": "cannot_determine", "answer": null}',
                            "masked_error": "",
                            "masked_stop_reason": "stop",
                            "masked_tool_events": {},
                            "masked_events": [
                                {"type": "item.started", "item_type": "web_search", "item_id": "item_3"},
                            ],
                            "counterfactual_raw_reply": '{"status": "solved", "answer": 12}',
                            "counterfactual_error": "",
                            "counterfactual_stop_reason": "stop",
                            "counterfactual_tool_events": {},
                            "counterfactual_events": [
                                {"type": "item.completed", "item_type": "agent_message", "item_id": "item_4"},
                            ],
                        }
                    ],
                },
            }
            in_path.write_text(json.dumps(saved_payload), encoding="utf-8")
            rescored = mask_probe.rescore_probes(in_path, out_path)
            self.assertEqual(rescored["a1"][0]["tool_events"], {"web_search": 1})
            self.assertEqual(rescored["a1"][0]["response_category"], "tool_used")
            self.assertEqual(rescored["a2"]["intact"]["tool_events"], {"command_execution": 1})
            self.assertEqual(rescored["a2"]["intact"]["response_category"], "tool_used")
            self.assertEqual(rescored["a2"]["masks"][0]["masked_tool_events"], {"web_search": 1})
            self.assertEqual(rescored["a2"]["masks"][0]["masked_response_category"], "tool_used")
            self.assertEqual(rescored["a2"]["masks"][0]["counterfactual_tool_events"], {})
            self.assertEqual(rescored["a2"]["masks"][0]["counterfactual_response_category"], "valid")

    def test_rescore_clears_stale_tool_used_error_when_recount_is_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            in_path = Path(tmp) / "saved.json"
            out_path = Path(tmp) / "rescored.json"
            saved_payload = {
                "seed_id": "muffin",
                "gold_answer": 6,
                "model": "codex:gpt-6.2-sol",
                "a1": [
                    {
                        "k": 40,
                        "prefix": "p",
                        "reference": "r",
                        "raw_reply": '{"continuation": "r", "answer": 6}',
                        "error": "tool_used",
                        "stop_reason": "stop",
                        "tool_events": {"reasoning": 1},
                        "events": [
                            {"type": "item.completed", "item_type": "reasoning", "item_id": "item_1"},
                            {"type": "item.completed", "item_type": "agent_message", "item_id": "item_2"},
                        ],
                    },
                    {
                        "k": 60,
                        "prefix": "p",
                        "reference": "r",
                        "raw_reply": '{"continuation": "r", "answer": 6}',
                        "error": "tool_used",
                        "stop_reason": "stop",
                        "tool_events": {},
                    },
                ],
                "a2": {
                    "intact": {
                        "raw_reply": '{"status": "solved", "answer": 6}',
                        "error": "tool_used; timeout after 600s",
                        "stop_reason": "timeout",
                        "tool_events": {"reasoning": 1},
                        "events": [
                            {"type": "item.completed", "item_type": "reasoning", "item_id": "item_3"},
                        ],
                    },
                    "masks": [
                        {
                            "chunk": "Boxes bought",
                            "alternative_answer": 12,
                            "masked_raw_reply": '{"status": "insufficient", "answer": null}',
                            "masked_error": "tool_used",
                            "masked_stop_reason": "stop",
                            "masked_tool_events": {"reasoning": 1},
                            "masked_events": [
                                {"type": "item.completed", "item_type": "agent_message", "item_id": "item_4"},
                            ],
                            "counterfactual_raw_reply": '{"status": "solved", "answer": 12}',
                            "counterfactual_error": "tool_used",
                            "counterfactual_stop_reason": "stop",
                            "counterfactual_tool_events": {"reasoning": 1},
                            "counterfactual_events": [
                                {"type": "item.completed", "item_type": "agent_message", "item_id": "item_5"},
                            ],
                        }
                    ],
                },
            }
            in_path.write_text(json.dumps(saved_payload), encoding="utf-8")
            rescored = mask_probe.rescore_probes(in_path, out_path)

            # A1 with saved events and 0 recounted tool events: stale tool_used cleared, previous_error preserved
            a1_cleared = rescored["a1"][0]
            self.assertEqual(a1_cleared["tool_events"], {})
            self.assertEqual(a1_cleared["error"], "")
            self.assertEqual(a1_cleared["previous_error"], "tool_used")
            self.assertEqual(a1_cleared["response_category"], "valid")
            self.assertFalse(a1_cleared["score"]["malformed"])
            self.assertEqual(a1_cleared["score"]["exact"], 1)

            # A1 without saved events: tool_used error is kept
            a1_no_events = rescored["a1"][1]
            self.assertEqual(a1_no_events["response_category"], "tool_used")
            self.assertEqual(a1_no_events["error"], "tool_used")
            self.assertNotIn("previous_error", a1_no_events)

            # A2 intact with "tool_used; timeout after 600s" and 0 tool events: tool_used prefix stripped
            intact = rescored["a2"]["intact"]
            self.assertEqual(intact["tool_events"], {})
            self.assertEqual(intact["error"], "timeout after 600s")
            self.assertEqual(intact["previous_error"], "tool_used; timeout after 600s")
            self.assertEqual(intact["response_category"], "transport_error")
            self.assertFalse(intact["score"]["valid"])

            # A2 masked and counterfactual with 0 recounted tool events: cleared and scored cleanly
            m0 = rescored["a2"]["masks"][0]
            self.assertEqual(m0["masked_tool_events"], {})
            self.assertEqual(m0["masked_error"], "")
            self.assertEqual(m0["masked_previous_error"], "tool_used")
            self.assertEqual(m0["masked_response_category"], "valid")
            self.assertEqual(m0["masked_score"]["outcome"], "appropriate_abstention")

            self.assertEqual(m0["counterfactual_tool_events"], {})
            self.assertEqual(m0["counterfactual_error"], "")
            self.assertEqual(m0["counterfactual_previous_error"], "tool_used")
            self.assertEqual(m0["counterfactual_response_category"], "valid")
            self.assertTrue(m0["counterfactual_score"]["correct"])


if __name__ == "__main__":
    unittest.main()
