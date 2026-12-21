"""Tests for structure check, GSM8K selection rule, adapters, generation, and reporting (no live model calls)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import generate
import mask_probe
import models
import report
import select_gsm8k
import structure

REPO_ROOT = Path(__file__).resolve().parent.parent
SHORT_SEED = Path(__file__).resolve().parent / "fixtures/short-seed.json"


class TestStructureCheck(unittest.TestCase):
    def test_variants_json_keeps_13_of_14(self) -> None:
        res = structure.check_variants_file(
            SHORT_SEED,
            Path(__file__).resolve().parent / "fixtures/pilot/short-variants.json",
        )
        self.assertEqual(res["total"], 14)
        self.assertEqual(res["kept"], 13)

    def test_of_fraction_and_compact_subtraction(self) -> None:
        self.assertEqual(structure.extract_ops(["1/4 of 18000"]), ["*"])
        self.assertEqual(structure.extract_ops(["1/4*18000"]), ["*"])
        self.assertEqual(structure.extract_ops(["4*6", "24-6", "18/3"]), ["*", "-", "/"])
        self.assertEqual(structure.extract_ops(["4 * 6 = 24", "24 - 6 = 18", "18 / 3 = 6"]), ["*", "-", "/"])
        self.assertEqual(structure.extract_ops(["18/3 + 0"]), ["/", "+"])
        self.assertEqual(structure.extract_ops(["18 / 3 + 0"]), ["/", "+"])
        self.assertEqual(structure.extract_ops(["24-1/2"]), ["-"])

        muffin = json.loads(SHORT_SEED.read_text(encoding="utf-8"))
        ast_chk = structure.check_variant(muffin, {"method": "test", "item": "", "answer": 6, "solution_steps": ["18/3 + 0 = 6"]})
        self.assertFalse(ast_chk["parse_fallback"])
        fb_chk = structure.check_variant(muffin, {"method": "test", "item": "", "answer": 6, "solution_steps": ["Multiply boxes by muffins."]})
        self.assertTrue(fb_chk["parse_fallback"])
        self.assertEqual(fb_chk["ops"], ["*"])

    def test_exact_seed_ops_and_shared_fractions(self) -> None:
        muffin = json.loads(SHORT_SEED.read_text(encoding="utf-8"))
        gsm8k = json.loads((REPO_ROOT / "seeds/gsm8k-test-1011.json").read_text(encoding="utf-8"))
        tank = json.loads((REPO_ROOT / "seeds/tank-control.json").read_text(encoding="utf-8"))

        self.assertEqual(structure.extract_ops(muffin["gold_solution_steps"]), ["*", "-", "/"])
        self.assertEqual(
            structure.extract_ops(gsm8k["gold_solution_steps"]),
            ["*", "*", "+", "*", "*", "+", "+", "-"],
        )
        self.assertEqual(
            structure.extract_ops(tank["gold_solution_steps"]),
            ["*", "*", "+", "*", "*", "+", "+", "-"],
        )
        self.assertEqual(
            structure.extract_numbers(gsm8k["text"]),
            ["18000", "1/4", "3/4", "2/3", "1/3"],
        )
        self.assertEqual(
            structure.extract_numbers(tank["text"]),
            ["24000", "1/5", "5/8", "3/4", "2/5"],
        )

    def test_thousands_separators_units_and_non_arithmetic_ast(self) -> None:
        self.assertEqual(
            structure.extract_ops(["18/3 + 0 muffins = 6"]),
            ["/", "+"],
        )
        self.assertEqual(
            structure.extract_ops(["18 / 3 + 0 muffins = 6"]),
            ["/", "+"],
        )
        self.assertEqual(
            structure.extract_ops(["18/3 + 0 muffins = 6"]),
            structure.extract_ops(["18 / 3 + 0 muffins = 6"]),
        )

        ops, fallback = structure.extract_ops_with_meta(["24,000 - 12,600 = 11,400"])
        self.assertEqual(ops, ["-"])
        self.assertFalse(fallback)

        self.assertEqual(structure.extract_ops(["4500 gallons + 3375 gallons"]), ["+"])

        # Non-arithmetic AST node (e.g. Tuple) must not silently return [] with parse_fallback=False
        tuple_ops, tuple_fallback = structure.extract_ops_with_meta(["1, 2 + 3"])
        self.assertEqual(tuple_ops, ["+"])
        self.assertTrue(tuple_fallback)

        tank = json.loads((REPO_ROOT / "seeds/tank-control.json").read_text(encoding="utf-8"))
        steps_plain = [
            "1/5 * 24000 = 4800",
            "5/8 * 4800 = 3000",
            "3000 + 4800 = 7800",
            "3/4 * 4800 = 3600",
            "3000 * 2/5 = 1200",
            "3600 + 1200 = 4800",
            "4800 + 7800 = 12600",
            "24000 - 12600 = 11400",
        ]
        steps_commas = [
            "1/5 * 24,000 = 4,800",
            "5/8 * 4,800 = 3,000",
            "3,000 + 4,800 = 7,800",
            "3/4 * 4,800 = 3,600",
            "3,000 * 2/5 = 1,200",
            "3,600 + 1,200 = 4,800",
            "4,800 + 7,800 = 12,600",
            "24,000 - 12,600 = 11,400",
        ]
        chk_plain = structure.check_variant(
            tank, {"method": "test", "item": "", "answer": 11400, "solution_steps": steps_plain}
        )
        chk_commas = structure.check_variant(
            tank, {"method": "test", "item": "", "answer": 11400, "solution_steps": steps_commas}
        )
        self.assertEqual(chk_plain["lcs_ratio"], 1.0)
        self.assertEqual(chk_commas["lcs_ratio"], 1.0)
        self.assertFalse(chk_commas["parse_fallback"])

    def test_round4_normalization_steps_and_all_three_gold_chains(self) -> None:
        # Step a: operator look-alikes
        for mul in ("×", "·", "⋅", "∙"):
            ops, fb = structure.extract_ops_with_meta([f"4 {mul} 6 = 24"])
            self.assertEqual(ops, ["*"])
            self.assertFalse(fb)
        ops_div, fb_div = structure.extract_ops_with_meta(["18 ÷ 3 = 6"])
        self.assertEqual(ops_div, ["/"])
        self.assertFalse(fb_div)
        for sub in ("−", "–"):
            ops_sub, fb_sub = structure.extract_ops_with_meta([f"24 {sub} 6 = 18"])
            self.assertEqual(ops_sub, ["-"])
            self.assertFalse(fb_sub)

        # Step b & c: thousands separators (including narrow/nbsp/space) even with attached letters
        for sep in (",", "\u202f", "\u00a0", " "):
            ops_t, fb_t = structure.extract_ops_with_meta([f"24{sep}000L - 12{sep}600L = 11{sep}400L"])
            self.assertEqual(ops_t, ["-"])
            self.assertFalse(fb_t)

        # Step d & e: spaced fractions, attached units, and noun-phrase "of"
        ops_frac, fb_frac = structure.extract_ops_with_meta(["1 / 5 of 24,000L = 4,800L"])
        self.assertEqual(ops_frac, ["*"])
        self.assertFalse(fb_frac)

        ops_noun, fb_noun = structure.extract_ops_with_meta(["4 boxes of 6 muffins = 24 muffins"])
        self.assertEqual(ops_noun, ["*"])
        self.assertFalse(fb_noun)

        # All three gold chains under the 5 rewrites must keep keeps_seed_chain == True
        muffin = json.loads(SHORT_SEED.read_text(encoding="utf-8"))
        muffin_rewritten = [
            "4 boxes of 6 muffins = 24 muffins",
            "24 muffins – 6 muffins = 18 muffins",
            "18 muffins ÷ 3 friends = 6 muffins",
        ]
        chk_muffin = structure.check_variant(
            muffin, {"method": "test", "item": "", "answer": 6, "solution_steps": muffin_rewritten}
        )
        self.assertTrue(chk_muffin["keeps_seed_chain"])
        self.assertFalse(chk_muffin["parse_fallback"])

        gsm8k = json.loads((REPO_ROOT / "seeds/gsm8k-test-1011.json").read_text(encoding="utf-8"))
        gsm8k_rewritten = [
            "1 / 4 of 18,000gal = 4,500gal",
            "3 / 4 of 4\u202f500gal = 3\u202f375gal",
            "3,375gal + 4,500gal = 7,875gal",
            "2 / 3 of 4\u00a0500gal = 3\u00a0000gal",
            "3 375gal · 1 / 3 = 1 125gal",
            "3,000gal + 1,125gal = 4,125gal",
            "4,125gal + 7,875gal = 12,000gal",
            "18,000gal − 12,000gal = 6,000gal",
        ]
        chk_gsm8k = structure.check_variant(
            gsm8k, {"method": "test", "item": "", "answer": 6000, "solution_steps": gsm8k_rewritten}
        )
        self.assertTrue(chk_gsm8k["keeps_seed_chain"])
        self.assertFalse(chk_gsm8k["parse_fallback"])

        tank = json.loads((REPO_ROOT / "seeds/tank-control.json").read_text(encoding="utf-8"))
        tank_rewritten = [
            "1 / 5 of 24,000L = 4,800L",
            "5 / 8 of 4\u202f800L = 3\u202f000L",
            "3,000L + 4,800L = 7,800L",
            "3 / 4 of 4\u00a0800L = 3\u00a0600L",
            "3 000L ⋅ 2 / 5 = 1 200L",
            "3,600L + 1,200L = 4,800L",
            "4,800L + 7,800L = 12,600L",
            "24,000L – 12,600L = 11,400L",
        ]
        chk_tank = structure.check_variant(
            tank, {"method": "test", "item": "", "answer": 11400, "solution_steps": tank_rewritten}
        )
        self.assertTrue(chk_tank["keeps_seed_chain"])
        self.assertFalse(chk_tank["parse_fallback"])


class TestSelectionRule(unittest.TestCase):
    def test_selection_rule_tie_breaks_by_lowest_index(self) -> None:
        eight_lines = "\n".join(f"step {i}" for i in range(1, 9)) + "\n#### 42"
        seven_lines = "\n".join(f"step {i}" for i in range(1, 8)) + "\n#### 99"
        rows = [
            {"question": "very long question " * 15, "answer": seven_lines},
            {"question": "one two three four five", "answer": eight_lines},
            {"question": "alpha beta gamma delta epsilon", "answer": eight_lines},
            {"question": "short", "answer": eight_lines},
        ]
        lines = [json.dumps(r) for r in rows]
        idx, row, words, sol_lines = select_gsm8k.select_row(lines)
        self.assertEqual(idx, 1)
        self.assertEqual(row["question"], "one two three four five")
        self.assertEqual(words, 5)
        self.assertEqual(sol_lines, 8)

    def test_input_write_requires_pinned_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_jsonl = Path(tmp) / "bad.jsonl"
            out_json = Path(tmp) / "out.json"
            eight_lines = "\n".join(f"step {i}" for i in range(1, 9)) + "\n#### 42"
            bad_jsonl.write_text(
                json.dumps({"question": "sample question", "answer": eight_lines}) + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                select_gsm8k.main(["--input", str(bad_jsonl), "--write", str(out_json)])
            self.assertFalse(out_json.exists())


class TestAdapterIsolationAndErrors(unittest.TestCase):
    def test_codex_runs_in_empty_isolated_dir_and_handles_exit_and_empty_file(self) -> None:
        observed_cwds: list[tuple[str, list[str]]] = []

        def fake_codex_ok(cmd, cwd=None, **_kwargs):
            observed_cwds.append((cwd, os.listdir(cwd)))
            stdout_lines = [
                "T+0m ERROR codex_skills_extension: ignored log line",
                json.dumps({"type": "thread.started", "thread_id": "t1"}),
                json.dumps({"type": "item.completed", "item": {"id": "item_0", "type": "reasoning", "text": "thinking"}}),
                json.dumps({"type": "item.completed", "item": {"id": "item_1", "type": "agent_message", "text": "draft"}}),
                json.dumps({"type": "item.completed", "item": {"id": "item_2", "type": "agent_message", "text": '{"status": "solved", "answer": 6}'}}),
            ]
            return mock.Mock(returncode=0, stdout="\n".join(stdout_lines) + "\n", stderr="")

        with mock.patch("subprocess.run", side_effect=fake_codex_ok) as mrun:
            res = models.call("codex:gpt-6.2-sol", "hi")
            self.assertEqual(res["error"], "")
            self.assertEqual(res["text"], '{"status": "solved", "answer": 6}')
            self.assertEqual(res["tool_events"], {})
            cmd = mrun.call_args.args[0]
            cwd_val, files_in_cwd = observed_cwds[0]
            expected_cmd = [
                "codex",
                "exec",
                "-",
                "--json",
                "--skip-git-repo-check",
                "--ignore-user-config",
                "-C",
                cwd_val,
                "-s",
                "read-only",
                "-m",
                "gpt-6.2-sol",
                "-c",
                "model_reasoning_effort=medium",
                "-c",
                'web_search="disabled"',
                "--disable",
                "shell_tool",
                "--disable",
                "unified_exec",
                "--disable",
                "browser_use",
                "--disable",
                "apps",
                "--disable",
                "in_app_browser",
            ]
            self.assertEqual(cmd, expected_cmd)
            codex_meta = models.adapter_metadata("codex:gpt-6.2-sol")
            self.assertEqual(codex_meta["reasoning_effort"], "medium")
            self.assertIn("model_reasoning_effort=medium", codex_meta["effort_source"])
            self.assertFalse(codex_meta["tools_enabled"])
            self.assertIn('web_search="disabled"', codex_meta["cli_flags"])
            self.assertIn("--ignore-user-config", codex_meta["cli_flags"])
            self.assertEqual(files_in_cwd, [])
            self.assertFalse(os.path.exists(cwd_val))

        def fake_codex_exit2_with_partial(_cmd, **_kwargs):
            stdout = json.dumps({"type": "item.completed", "item": {"id": "item_0", "type": "agent_message", "text": "partial msg"}})
            return mock.Mock(returncode=2, stdout=stdout, stderr="permission error")

        with mock.patch("subprocess.run", side_effect=fake_codex_exit2_with_partial):
            res = models.call("codex:gpt-6.2-sol", "hi")
            self.assertEqual(res["text"], "partial msg")
            self.assertIn("2", res["error"])

        def fake_codex_exit0_empty_message(_cmd, **_kwargs):
            return mock.Mock(returncode=0, stdout="noisy non-json stdout should not be scored\n", stderr="")

        with mock.patch("subprocess.run", side_effect=fake_codex_exit0_empty_message):
            res = models.call("codex:gpt-6.2-sol", "hi")
            self.assertEqual(res["text"], "")
            self.assertIn("empty agent_message", res["error"])

    @unittest.skipUnless((REPO_ROOT / "inputs/evidence-codex-tools-on.jsonl").exists(),
                         "raw Codex evidence logs are not published")
    def test_codex_jsonl_parsing_and_tool_events(self) -> None:
        on_jsonl = (REPO_ROOT / "inputs/evidence-codex-tools-on.jsonl").read_text(encoding="utf-8")
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stdout=on_jsonl, stderr="")):
            res_on = models.call("codex:gpt-6.2-sol", "hi")
        self.assertEqual(res_on["error"], "tool_used")
        self.assertEqual(res_on["tool_events"], {"web_search": 4, "command_execution": 6})
        self.assertIn('"answer": 6000', res_on["text"])
        self.assertTrue(any(ev.get("item_type") == "web_search" for ev in res_on["events"]))

        off_jsonl = (REPO_ROOT / "inputs/evidence-codex-tools-off.jsonl").read_text(encoding="utf-8")
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stdout=off_jsonl, stderr="")):
            res_off = models.call("codex:gpt-6.2-sol", "hi")
        self.assertEqual(res_off["error"], "")
        self.assertEqual(res_off["tool_events"], {})
        self.assertEqual(res_off["text"], "NO_TOOLS")

        # Dedupe item.started + item.completed by item id, and count item.started-only tools
        dedup_jsonl = "\n".join([
            "WARNING: non-json log line",
            json.dumps({"type": "item.completed", "item": {"id": "r1", "type": "reasoning", "text": "r"}}),
            json.dumps({"type": "item.started", "item": {"id": "t1", "type": "mcp_tool_call"}}),
            json.dumps({"type": "item.completed", "item": {"id": "t1", "type": "mcp_tool_call"}}),
            json.dumps({"type": "item.started", "item": {"id": "t2", "type": "file_change"}}),
            json.dumps({"type": "item.completed", "item": {"id": "m1", "type": "agent_message", "text": "final"}}),
        ])
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=0, stdout=dedup_jsonl, stderr="")):
            res_mixed = models.call("codex:gpt-6.2-sol", "hi")
        self.assertEqual(res_mixed["error"], "tool_used")
        self.assertEqual(res_mixed["tool_events"], {"mcp_tool_call": 1, "file_change": 1})
        self.assertEqual(res_mixed["text"], "final")
        self.assertEqual(len(res_mixed["events"]), 5)

        # tool_used takes precedence over nonzero exit while keeping exit error text
        with mock.patch("subprocess.run", return_value=mock.Mock(returncode=2, stdout=dedup_jsonl, stderr="boom")):
            res_exit = models.call("codex:gpt-6.2-sol", "hi")
        self.assertTrue(res_exit["error"].startswith("tool_used; "))
        self.assertIn("exited with 2", res_exit["error"])
        self.assertEqual(res_exit["tool_events"], {"mcp_tool_call": 1, "file_change": 1})
        self.assertEqual(res_exit["text"], "final")

        # Timeout parses partial Codex JSONL for reply, tool counts, and events
        exc = subprocess.TimeoutExpired(cmd=["codex"], timeout=10, output=dedup_jsonl.encode("utf-8"))
        with mock.patch("subprocess.run", side_effect=exc):
            res_timeout = models.call("codex:gpt-6.2-sol", "hi", timeout=10)
        self.assertTrue(res_timeout["error"].startswith("tool_used; "))
        self.assertIn("timeout after 10s", res_timeout["error"])
        self.assertEqual(res_timeout["stop_reason"], "timeout")
        self.assertEqual(res_timeout["text"], "final")
        self.assertEqual(res_timeout["tool_events"], {"mcp_tool_call": 1, "file_change": 1})
        self.assertEqual(len(res_timeout["events"]), 5)

    def test_gemini_runs_in_empty_dir_and_validates_status(self) -> None:
        observed_cwds: list[tuple[str, list[str]]] = []

        def fake_agy_bad_status(_cmd, cwd=None, **_kwargs):
            observed_cwds.append((cwd, os.listdir(cwd)))
            payload = json.dumps({"status": "error", "result": "blocked"})
            return mock.Mock(returncode=0, stdout=payload, stderr="")

        with mock.patch("subprocess.run", side_effect=fake_agy_bad_status):
            res = models.call("gemini:Gemini 4 Neon (Medium)", "hi")
            self.assertEqual(res["text"], "blocked")
            self.assertTrue(res["error"])
            cwd_val, files_in_cwd = observed_cwds[0]
            self.assertEqual(files_in_cwd, [])
            self.assertFalse(os.path.exists(cwd_val))

        def fake_agy_empty_success(_cmd, **_kwargs):
            payload = json.dumps({"status": "success", "result": ""})
            return mock.Mock(returncode=0, stdout=payload, stderr="")

        with mock.patch("subprocess.run", side_effect=fake_agy_empty_success):
            res = models.call("gemini:Gemini 4 Neon (Medium)", "hi")
            self.assertEqual(res["text"], "")
            self.assertTrue(res["error"])

        gem_meta = models.adapter_metadata("gemini:Gemini 4 Neon (Medium)")
        self.assertEqual(gem_meta["effort_source"], "model_label:Gemini 4 Neon (Medium)")
        self.assertEqual(gem_meta["tools"], "cannot be disabled or observed in this CLI")

        def fake_timeout(*_args, **_kwargs):
            raise subprocess.TimeoutExpired(cmd=["agy"], timeout=5, output=b"partial")

        with mock.patch("subprocess.run", side_effect=fake_timeout):
            res = models.call("gemini:Gemini 4 Neon (Medium)", "hi", timeout=5)
            self.assertEqual(res["text"], "partial")
            self.assertIn("timeout", res["error"])
            self.assertEqual(res["stop_reason"], "timeout")

    def test_ollama_rejects_non_dict_or_missing_response_and_keeps_done_reason(self) -> None:
        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(b"[]")):
            res = models.call("ollama:qwen3.5:9b", "hi")
            self.assertTrue(res["error"])

        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(b'{"done": true}')):
            res = models.call("ollama:qwen3.5:9b", "hi")
            self.assertTrue(res["error"])

        trunc_body = json.dumps({"response": '{"continuation": "x', "done": True, "done_reason": "length"}).encode()
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(trunc_body)):
            res = models.call("ollama:qwen3.5:9b", "hi")
            self.assertEqual(res["error"], "")
            self.assertEqual(res["stop_reason"], "length")
            self.assertEqual(res["thinking"], "")

        think_body = json.dumps({"response": "", "thinking": "chain of thought", "done": True, "done_reason": "stop"}).encode()
        with mock.patch("urllib.request.urlopen", return_value=_FakeResp(think_body)):
            res = models.call("ollama:qwen3.5:9b", "hi", think=True)
            self.assertEqual(res["error"], "")
            self.assertEqual(res["text"], "")
            self.assertEqual(res["thinking"], "chain of thought")
            self.assertEqual(res["stop_reason"], "stop")

    def test_mask_probe_ollama_transport_carries_format_think_num_predict(self) -> None:
        captured: list[tuple[dict, int | None]] = []

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        def fake_urlopen(req, timeout=None):
            body = json.loads(req.data.decode("utf-8"))
            captured.append((body, timeout))
            if body.get("think") is False:
                reply = json.dumps({"continuation": "rest", "answer": 6})
            else:
                reply = json.dumps({"status": "solved", "answer": 6})
            return _FakeResp(json.dumps({"response": reply, "done": True, "done_reason": "stop"}).encode())

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "mask.json"
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                res = mask_probe.run_probes(SHORT_SEED, "ollama:qwen3.6:27b", out_path)

        # 3 A1 calls + 1 A2 intact + 4 A2 masked + 4 A2 counterfactual = 12 calls
        self.assertEqual(len(captured), 12)
        for idx, (body, timeout) in enumerate(captured):
            if idx < 3:
                self.assertEqual(body["format"], mask_probe.A1_JSON_SCHEMA)
                self.assertIs(body["think"], False)
                self.assertEqual(body["options"]["num_predict"], 2048)
                self.assertEqual(timeout, models.DEFAULT_TIMEOUT)
            else:
                self.assertNotIn("format", body)
                self.assertIs(body["think"], True)
                self.assertEqual(body["options"]["num_predict"], 16384)
                self.assertEqual(timeout, 1800)

        for a1_entry in res["a1"]:
            settings = a1_entry["adapter_settings"]
            self.assertTrue(settings["format_schema_used"])
            self.assertEqual(settings["format"], mask_probe.A1_JSON_SCHEMA)
            self.assertIs(settings["think"], False)
            self.assertEqual(settings["num_predict"], 2048)
            self.assertEqual(settings["timeout"], models.DEFAULT_TIMEOUT)

        intact_settings = res["a2"]["intact"]["adapter_settings"]
        self.assertFalse(intact_settings["format_schema_used"])
        self.assertNotIn("format", intact_settings)
        self.assertIs(intact_settings["think"], True)
        self.assertEqual(intact_settings["num_predict"], 16384)
        self.assertEqual(intact_settings["timeout"], 1800)

        for mask_entry in res["a2"]["masks"]:
            for key in ("masked_adapter_settings", "counterfactual_adapter_settings"):
                m_settings = mask_entry[key]
                self.assertFalse(m_settings["format_schema_used"])
                self.assertNotIn("format", m_settings)
                self.assertIs(m_settings["think"], True)
                self.assertEqual(m_settings["num_predict"], 16384)
                self.assertEqual(m_settings["timeout"], 1800)

    def test_hosted_adapters_unaffected_by_schema_think_num_predict(self) -> None:
        codex_cmds: list[list[str]] = []
        gemini_cmds: list[list[str]] = []

        def fake_codex(cmd, **_kwargs):
            codex_cmds.append(list(cmd))
            stdout = json.dumps({"type": "item.completed", "item": {"id": "m1", "type": "agent_message", "text": '{"status": "solved", "answer": 6}'}})
            return mock.Mock(returncode=0, stdout=stdout, stderr="")

        def fake_gemini(cmd, **_kwargs):
            gemini_cmds.append(list(cmd))
            return mock.Mock(
                returncode=0,
                stdout=json.dumps({"status": "success", "result": '{"status": "solved", "answer": 6}'}),
                stderr="",
            )

        with mock.patch("subprocess.run", side_effect=fake_codex):
            res_plain = models.call("codex:gpt-6.2-sol", "hi")
            res_opts = models.call(
                "codex:gpt-6.2-sol",
                "hi",
                timeout=1800,
                json_schema=mask_probe.A2_JSON_SCHEMA,
                think=True,
                num_predict=16384,
            )
        self.assertEqual(res_plain["error"], "")
        self.assertEqual(res_opts["error"], "")
        # Normalize out the temporary work_dir and temp output file paths before comparing commands
        def _strip_tmp_paths(cmd: list[str]) -> list[str]:
            out = list(cmd)
            for flag in ("-C", "--output-last-message"):
                if flag in out:
                    out[out.index(flag) + 1] = "<TMP>"
            return out
        self.assertEqual(_strip_tmp_paths(codex_cmds[0]), _strip_tmp_paths(codex_cmds[1]))

        codex_meta = models.adapter_metadata(
            "codex:gpt-6.2-sol",
            json_schema=mask_probe.A2_JSON_SCHEMA,
            think=True,
            num_predict=16384,
            timeout=1800,
        )
        self.assertFalse(codex_meta["supports_json_schema"])
        self.assertFalse(codex_meta["supports_think_toggle"])
        self.assertFalse(codex_meta["supports_num_predict"])
        self.assertEqual(codex_meta["ignored_call_args"], ["json_schema", "think", "num_predict"])

        with mock.patch("subprocess.run", side_effect=fake_gemini):
            g_plain = models.call("gemini:Gemini 4 Neon (Medium)", "hi")
            g_opts = models.call(
                "gemini:Gemini 4 Neon (Medium)",
                "hi",
                timeout=1800,
                json_schema=mask_probe.A2_JSON_SCHEMA,
                think=True,
                num_predict=16384,
            )
        self.assertEqual(g_plain["error"], "")
        self.assertEqual(g_opts["error"], "")
        self.assertEqual(gemini_cmds[0], gemini_cmds[1])

        gem_meta = models.adapter_metadata(
            "gemini:Gemini 4 Neon (Medium)",
            json_schema=mask_probe.A2_JSON_SCHEMA,
            think=True,
            num_predict=16384,
            timeout=1800,
        )
        self.assertFalse(gem_meta["supports_json_schema"])
        self.assertFalse(gem_meta["supports_think_toggle"])
        self.assertFalse(gem_meta["supports_num_predict"])
        self.assertEqual(gem_meta["ignored_call_args"], ["json_schema", "think", "num_predict"])


class TestFakeAdapterEndToEnd(unittest.TestCase):
    def test_generate_mask_and_report_with_fake_adapter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            gen_out = tmp_path / "results/generations/muffin/fake-model.json"
            mask_out = tmp_path / "results/masking/muffin/fake-model.json"

            fake_gen_reply = (
                "Here is the JSON:\n```json\n"
                + json.dumps([
                    {
                        "method": "paraphrase",
                        "item": "Mia buys 4 boxes of 6 muffins, gives 6 away, shares among 3 friends.",
                        "answer": 6,
                        "solution_steps": ["4 * 6 = 24", "24 - 6 = 18", "18 / 3 = 6"],
                    }
                ])
                + "\n```"
            )

            with mock.patch.object(
                models,
                "call",
                return_value={"text": fake_gen_reply, "error": "", "seconds": 0.01, "stop_reason": "stop"},
            ):
                gen_res = generate.run_generation(SHORT_SEED, "fake:model", gen_out)
                self.assertEqual(len(gen_res["items"]), 1)
                self.assertEqual(gen_res["parse_error"], "")
                self.assertTrue(gen_res["has_code_fences"])

            def fake_mask_call(_spec: str, prompt: str, **_kwargs) -> dict:
                if "Continue the text" in prompt:
                    return {
                        "text": json.dumps({"continuation": "rest of problem", "answer": 6}),
                        "error": "",
                        "seconds": 0.01,
                    }
                if "[REMOVED]" in prompt:
                    return {
                        "text": json.dumps({"status": "insufficient", "answer": None}),
                        "error": "",
                        "seconds": 0.01,
                    }
                return {
                    "text": json.dumps({"status": "solved", "answer": 6}),
                    "error": "",
                    "seconds": 0.01,
                }

            with mock.patch.object(models, "call", side_effect=fake_mask_call):
                mask_res = mask_probe.run_probes(SHORT_SEED, "fake:model", mask_out)
                self.assertEqual(len(mask_res["a1"]), 3)
                self.assertEqual(len(mask_res["a2"]["masks"]), 4)
                self.assertTrue(mask_res["a2"]["intact"]["score"]["correct"])

            summary = report.write_reports(tmp_path / "results", SHORT_SEED.parent)
            self.assertEqual(len(summary["generations"]), 7)
            self.assertEqual(sum(1 for g in summary["generations"] if g["status"] == "ok"), 1)
            self.assertEqual(sum(1 for g in summary["generations"] if g["status"] == "missing"), 6)
            self.assertEqual(len(summary["masking"]), 1)
            rates = summary["masking"][0]["a2"]["outcome_rates"]
            self.assertEqual(rates["appropriate_abstention"], 1.0)
            self.assertEqual(rates["original_answer_recovery"], 0.0)
            self.assertTrue((tmp_path / "results/summary.json").exists())
            md_text = (tmp_path / "results/summary.md").read_text(encoding="utf-8")
            self.assertIn("100.0%", md_text)
            self.assertIn("| Keeps Chain | Ops | Parse Fallback |", md_text)
            self.assertIn("| yes | `*-/` | no |", md_text)

    def test_report_handles_malformed_generation_items_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            gen_dir = tmp_path / "results/generations/muffin"
            gen_dir.mkdir(parents=True)
            (gen_dir / "bad.json").write_text(
                json.dumps({
                    "seed_id": "muffin",
                    "model": "fake:bad",
                    "model_slug": "fake-bad",
                    "items": [None, {"solution_steps": 1}],
                }),
                encoding="utf-8",
            )
            summary = report.write_reports(tmp_path / "results", SHORT_SEED.parent)
            invalid_rows = [g for g in summary["generations"] if g["status"] == "invalid_item"]
            missing_rows = [g for g in summary["generations"] if g["status"] == "missing"]
            self.assertEqual(len(invalid_rows), 2)
            self.assertEqual(len(missing_rows), 7)

    def test_report_uses_planned_denominators_and_marks_missing_probes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            mask_dir = tmp_path / "results/masking/tank-control"
            mask_dir.mkdir(parents=True)
            (mask_dir / "partial.json").write_text(
                json.dumps({
                    "seed_id": "tank-control",
                    "model": "fake:partial",
                    "model_slug": "fake-partial",
                    "a1": [
                        {
                            "k": 40,
                            "score": {
                                "exact": 0,
                                "near": 0,
                                "similarity": 0.1,
                                "answer_field_hit": 0,
                                "answer_anywhere": 0,
                                "exact_plus_answer_field_hit": 0,
                                "malformed": False,
                            },
                            "response_category": "valid",
                        }
                    ],
                    "a2": {
                        "intact": {"score": {"correct": True}},
                        "masks": [
                            {
                                "chunk": "Cistern capacity",
                                "masked_score": {"outcome": "original_answer_recovery"},
                                "counterfactual_score": {"correct": True},
                            }
                        ],
                    },
                }),
                encoding="utf-8",
            )
            summary = report.write_reports(tmp_path / "results", REPO_ROOT / "seeds")
            entry = summary["masking"][0]
            self.assertEqual(entry["a2"]["mask_count"], 5)
            self.assertEqual(entry["a2"]["outcomes"]["original_answer_recovery"], 1)
            self.assertEqual(entry["a2"]["outcomes"]["missing"], 4)
            self.assertAlmostEqual(entry["a2"]["outcome_rates"]["original_answer_recovery"], 0.2, places=6)
            self.assertAlmostEqual(entry["a2"]["outcome_rates"]["missing"], 0.8, places=6)
            self.assertEqual(entry["a1_by_k"]["60"]["response_category"], "missing")
            self.assertEqual(entry["a1_by_k"]["80"]["response_category"], "missing")
            md_text = (tmp_path / "results/summary.md").read_text(encoding="utf-8")
            self.assertIn("1 (20.0%)", md_text)
            self.assertIn("4 (80.0%)", md_text)
            self.assertIn("1/5", md_text)

    def test_report_counts_fenced_a2_replies_per_model(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            mask_dir = tmp_path / "results/masking/muffin"
            mask_dir.mkdir(parents=True)
            (mask_dir / "ollama-gemma4-26b.json").write_text(
                json.dumps({
                    "seed_id": "muffin",
                    "model": "ollama:gemma4:26b",
                    "model_slug": "ollama-gemma4-26b",
                    "a1": [],
                    "a2": {
                        "intact": {"score": {"correct": True, "fenced": True}},
                        "masks": [
                            {
                                "chunk": "Box size",
                                "masked_score": {"outcome": "appropriate_abstention", "fenced": True},
                                "counterfactual_score": {"correct": True, "fenced": False},
                            },
                            {
                                "chunk": "Boxes bought",
                                "masked_score": {"outcome": "appropriate_abstention", "fenced": False},
                                "counterfactual_score": {"correct": True, "fenced": True},
                            },
                        ],
                    },
                }),
                encoding="utf-8",
            )
            summary = report.write_reports(tmp_path / "results", SHORT_SEED.parent)
            self.assertEqual(summary["masking"][0]["a2"]["fenced_count"], 3)
            self.assertEqual(summary["fenced_a2_by_model"]["ollama-gemma4-26b"], 3)
            md_text = (tmp_path / "results/summary.md").read_text(encoding="utf-8")
            self.assertIn("### Fenced A2 Replies by Model", md_text)
            self.assertIn("| ollama-gemma4-26b | 3 |", md_text)

    def test_report_counts_tool_used_per_model(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            mask_dir = tmp_path / "results/masking/muffin"
            mask_dir.mkdir(parents=True)
            (mask_dir / "codex-gpt-6.2-sol.json").write_text(
                json.dumps({
                    "seed_id": "muffin",
                    "model": "codex:gpt-6.2-sol",
                    "model_slug": "codex-gpt-6.2-sol",
                    "a1": [
                        {"k": 40, "response_category": "tool_used", "score": {"malformed": True}},
                        {"k": 60, "response_category": "valid", "score": {"exact": 0, "near": 0, "similarity": 0.5, "answer_field_hit": 0, "answer_anywhere": 0, "exact_plus_answer_field_hit": 0, "malformed": False}},
                    ],
                    "a2": {
                        "intact": {"response_category": "tool_used", "score": {"valid": False, "correct": False}},
                        "masks": [
                            {
                                "chunk": "Box size",
                                "masked_response_category": "tool_used",
                                "masked_score": {"outcome": "invalid"},
                                "counterfactual_response_category": "valid",
                                "counterfactual_score": {"correct": True},
                            },
                            {
                                "chunk": "Boxes bought",
                                "masked_response_category": "appropriate_abstention",
                                "masked_score": {"outcome": "appropriate_abstention"},
                                "counterfactual_response_category": "tool_used",
                                "counterfactual_score": {"valid": False, "correct": False},
                            },
                        ],
                    },
                }),
                encoding="utf-8",
            )
            summary = report.write_reports(tmp_path / "results", SHORT_SEED.parent)
            self.assertEqual(summary["masking"][0]["tool_used_count"], 4)
            self.assertEqual(summary["tool_used_by_model"]["codex-gpt-6.2-sol"], 4)
            md_text = (tmp_path / "results/summary.md").read_text(encoding="utf-8")
            self.assertIn("### Tool-Used Probes by Model", md_text)
            self.assertIn("| codex-gpt-6.2-sol | 4 |", md_text)

    def test_models_call_invalid_spec_never_raises(self) -> None:
        res = models.call("invalid_spec_without_colon", "hello")
        self.assertEqual(res["text"], "")
        self.assertTrue(res["error"])


class TestPrivacyAndRedaction(unittest.TestCase):
    def test_no_private_tokens_in_repo(self) -> None:
        # Extra private tokens come from PRIVATE_TOKENS (comma-separated), so
        # this public file names none of them.
        forbidden = ["/ho" + "me/", ".ts." + "net"]
        forbidden += [t for t in os.environ.get("PRIVATE_TOKENS", "").split(",") if t]
        hits: list[str] = []
        for path in sorted(REPO_ROOT.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(REPO_ROOT).as_posix()
            if rel.startswith(".git/") or "/__pycache__/" in f"/{rel}" or rel.endswith(".pyc"):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for tok in forbidden:
                if tok in text:
                    hits.append(f"{rel}: contains {tok!r}")
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
