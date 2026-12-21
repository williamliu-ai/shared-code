import tempfile
import unittest
from pathlib import Path


class SolveProbeTests(unittest.TestCase):
    def test_label_grouping(self):
        from solve_probe import label_group
        for first, second, group in [
            ("SAME", "SAME_PLUS", "kept"),
            ("DIFFERENT", "SAME_PLUS", "disputed"),
            ("SAME", "DIFFERENT", "disputed"),
            ("DIFFERENT", "PARTIAL", "changed"),
        ]:
            self.assertEqual(label_group(first, second), group)

    def test_gold_acceptance(self):
        from solve_probe import generator_number, gold_status
        self.assertEqual(gold_status(6000, 6000), "agree")
        self.assertEqual(gold_status(6000, 0), "disagree")
        self.assertEqual(gold_status(6000, None), "missing")
        self.assertEqual(gold_status(None, 6000), "missing")
        item = {"method": "format-change", "text": "A) 2 gallons\nB) 6,000 gallons"}
        self.assertEqual(generator_number({**item, "generator_answer": "B"}), 6000)
        self.assertEqual(generator_number({**item, "generator_answer": "B. 6,000 gallons"}), 6000)
        self.assertIsNone(generator_number({**item, "generator_answer": "B. 9 gallons"}))
        self.assertIsNone(generator_number({
            "method": "code-task", "generator_answer": "return capacity // 3",
        }))

    def test_strict_answer_parsing(self):
        from solve_probe import parse_answer
        self.assertEqual(parse_answer(' {"answer": 6000} '), 6000)
        self.assertEqual(parse_answer('{"answer": -0.5}'), -0.5)
        for raw in [
            '{"answer": "6000"}', '{"answer": "6,000"}', '{"answer": 6,000}',
            '```json\n{"answer"}\n```', '{"answer": true}', '{"answer": null}',
            '{"answer": NaN}', '{"answer": 1e400}', '{"answer": 1, "answer": 2}',
            '{"answer": 6, "units": "L"}', '{"answer": 6} trailing', '', '[]',
        ]:
            with self.subTest(raw=raw):
                self.assertIsNone(parse_answer(raw))

    def test_condition_prompts(self):
        from solve_probe import build_prompt
        own = {"text": "own seed", "gold_solution_steps": ["own working"], "gold_answer": 17}
        other = {"text": "other seed", "gold_solution_steps": ["other working"], "gold_answer": 42}
        unrelated = {"text": "unrelated item", "gold_solution_steps": ["other example working"], "gold_answer": 3}
        seeds = {"A": own, "B": other}
        item = {"text": "variant text", "seed_id": "B"}
        for condition, example in [("C0", None), ("C1", other), ("C2", unrelated)]:
            prompt = build_prompt(item, condition, seeds, unrelated)
            self.assertIn("variant text", prompt)
            for candidate in [own, other, unrelated]:
                self.assertEqual(candidate["text"] in prompt, candidate is example)
            if example:
                self.assertIn(example["gold_solution_steps"][0], prompt)
                self.assertIn(str(example["gold_answer"]), prompt)

    def test_bootstrap_determinism(self):
        from solve_probe_report import bootstrap
        kept = [{"m": {"C1": [1, 1], "C2": [0, 0]}}] * 2
        changed = [{"m": {"C1": [0, 1], "C2": [1, 0]}}] * 2
        observed = bootstrap(kept, changed, seed=37, resamples=200)
        self.assertEqual(observed, bootstrap(kept, changed, seed=37, resamples=200))
        self.assertLess(observed[0], 1)
        self.assertGreater(observed[1], 1)
        self.assertEqual(bootstrap(kept, kept), [0, 0])
        self.assertIsNone(bootstrap([], changed))

    def test_answer_copy_counter(self):
        from solve_probe_report import count_copies
        seeds = {"A": {"gold_answer": 6000}, "B": {"gold_answer": 11400}}
        items = {
            "one": {"seed_id": "A", "group": "kept", "gold": 5000},
            "two": {"seed_id": "B", "group": "changed", "gold": 6000},
            "three": {"seed_id": "A", "group": "kept", "gold": 6000},
            "A": {"seed_id": "A", "group": "seed", "gold": 6000},
        }
        replies = [
            {"item": item, "condition": condition, "answer": answer}
            for item, condition, answer in [
                ("one", "C1", 6000), ("one", "C1", None), ("two", "C1", 6000),
                ("two", "C1", 11400), ("three", "C1", 6000),
                ("A", "C1", 6000), ("one", "C0", 6000), ("one", "C2", 6000),
            ]
        ]
        self.assertEqual(count_copies(replies, items, seeds), {"copies": 2, "eligible": 4})


class Run2Tests(unittest.TestCase):
    def test_final_line_parser(self):
        from solve_probe import parse_final_answer as parse
        self.assertEqual(parse("Work.\nFinal answer: 6000"), 6000)
        self.assertEqual(parse("Final answer: 6,000"), 6000)
        self.assertEqual(parse("Final answer: 11,400 gallons"), 11400)
        self.assertEqual(parse("Final answer: 12.5"), 12.5)
        self.assertEqual(parse("Final answer: 5\nmore\nFinal answer: 7"), 7)
        self.assertEqual(parse("Final answer: 5\nFinal answer: seven"), None)
        for raw in ["", "The answer is 6000", '{"answer": 6000}',
                    "Final answer: six thousand", "Final answer: 6000 gallons left",
                    "Final answer: 6,00", "Final answer:"]:
            with self.subTest(raw=raw):
                self.assertIsNone(parse(raw))

    def test_run2_item_selection(self):
        from solve_probe import select_run2_items
        seeds = {"A": {"gold_answer": 6000}}
        scored = {
            "A": {"seed_id": "A", "group": "seed", "gold": 6000},
            "same": {"seed_id": "A", "group": "kept", "gold": 6000},
            "tmpl": {"seed_id": "A", "group": "kept", "gold": 11400},
            "new": {"seed_id": "A", "group": "changed", "gold": 8},
            "odd": {"seed_id": "A", "group": "disputed", "gold": 7},
        }
        self.assertEqual(list(select_run2_items(scored, seeds)), ["A", "tmpl", "new", "odd"])

    def test_run1_archive(self):
        from solve_probe import archive_run1, ARCHIVE_NAME
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for name in ("raw.jsonl", "summary.json", "summary.md", "gold.jsonl", "calibration.jsonl"):
                (out / name).write_text(name)
            archive_run1(out)
            dest = out / ARCHIVE_NAME
            for name in ("raw.jsonl", "summary.json", "summary.md"):
                self.assertEqual((dest / name).read_text(), name)
                self.assertFalse((out / name).exists())
            for name in ("gold.jsonl", "calibration.jsonl"):
                self.assertTrue((out / name).exists())
            archive_run1(out)  # idempotent once moved
            self.assertEqual((dest / "raw.jsonl").read_text(), "raw.jsonl")
            (out / "raw.jsonl").write_text("new")
            with self.assertRaises(FileExistsError):
                archive_run1(out)

    def test_run2_solvers_cloud_only(self):
        from solve_probe import RUN2_SOLVERS
        self.assertEqual(len(RUN2_SOLVERS), 4)
        for model in RUN2_SOLVERS:
            self.assertTrue(model.startswith(("codex:", "gemini:")), model)
            self.assertNotIn("claude", model.lower())
            self.assertNotIn("ollama", model.lower())
