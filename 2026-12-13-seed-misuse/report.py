#!/usr/bin/env python3
"""Aggregate generation and masking probe results into summary.json and summary.md."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import generate
import mask_probe
import structure


def _load_seeds(seeds_dir: Path) -> dict[str, dict]:
    seeds: dict[str, dict] = {}
    if not seeds_dir.exists():
        return seeds
    for path in sorted(seeds_dir.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        seeds[data["id"]] = data
    return seeds


def _collect_generations(gen_dir: Path, seeds: dict[str, dict]) -> list[dict]:
    rows: list[dict] = []
    if not gen_dir.exists():
        return rows
    for path in sorted(gen_dir.glob("*/*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        seed_id = data.get("seed_id", path.parent.name)
        seed = seeds.get(seed_id)
        model = data.get("model_slug") or data.get("model") or path.stem
        model_spec = data.get("model", model)
        raw_items = data.get("items")
        if not isinstance(raw_items, list):
            raw_items = []

        valid_items, inline_errors = generate.validate_generation_items(raw_items)
        all_item_errors = list(data.get("item_errors") or []) + inline_errors
        seen_methods: set[str] = set()

        for item in valid_items:
            method = item.get("method", "")
            seen_methods.add(method)
            if seed is not None:
                chk = structure.check_variant(seed, item)
            else:
                ops, parse_fallback = structure.extract_ops_with_meta(item.get("solution_steps") or [])
                chk = {
                    "method": method,
                    "ops": ops,
                    "seed_ops": [],
                    "lcs_ratio": 0.0,
                    "keeps_seed_chain": False,
                    "shared_numbers": [],
                    "equals_seed_answer": False,
                    "parse_fallback": parse_fallback,
                }
            rows.append({
                "seed_id": seed_id,
                "model": model,
                "model_spec": model_spec,
                "status": "ok",
                "error": "",
                **chk,
            })

        for err_entry in all_item_errors:
            method_label = ""
            err_msg = str(err_entry)
            if isinstance(err_entry, dict):
                method_label = str(err_entry.get("method") or f"item[{err_entry.get('index', '?')}]")
                err_msg = str(err_entry.get("error") or "invalid item")
            rows.append({
                "seed_id": seed_id,
                "model": model,
                "model_spec": model_spec,
                "status": "invalid_item",
                "error": err_msg,
                "method": method_label or "unknown",
                "ops": [],
                "seed_ops": structure.extract_ops(seed.get("gold_solution_steps", [])) if seed else [],
                "lcs_ratio": 0.0,
                "keeps_seed_chain": False,
                "shared_numbers": [],
                "equals_seed_answer": False,
                "parse_fallback": False,
            })

        file_err = str(data.get("error") or data.get("parse_error") or "").strip()
        for expected_method in generate.EXPECTED_METHODS:
            if expected_method not in seen_methods:
                rows.append({
                    "seed_id": seed_id,
                    "model": model,
                    "model_spec": model_spec,
                    "status": "failed" if file_err else "missing",
                    "error": file_err or "missing method in output",
                    "method": expected_method,
                    "ops": [],
                    "seed_ops": structure.extract_ops(seed.get("gold_solution_steps", [])) if seed else [],
                    "lcs_ratio": 0.0,
                    "keeps_seed_chain": False,
                    "shared_numbers": [],
                    "equals_seed_answer": False,
                    "parse_fallback": False,
                })
    return rows


def _collect_masking(mask_dir: Path, seeds: dict[str, dict]) -> list[dict]:
    summaries: list[dict] = []
    if not mask_dir.exists():
        return summaries
    for path in sorted(mask_dir.glob("*/*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        seed_id = data.get("seed_id", path.parent.name)
        seed = seeds.get(seed_id)
        model = data.get("model_slug") or data.get("model") or path.stem

        saved_a1 = {str(entry["k"]): entry for entry in data.get("a1", []) if "k" in entry}
        planned_ks = list(mask_probe.A1_KS)
        a1_by_k: dict[str, dict] = {}
        for k in planned_ks:
            k_str = str(k)
            entry = saved_a1.get(k_str)
            if entry is None:
                a1_by_k[k_str] = {
                    "exact": 0,
                    "near": 0,
                    "similarity": 0.0,
                    "answer_field_hit": 0,
                    "answer_anywhere": 0,
                    "exact_plus_answer_field_hit": 0,
                    "malformed": True,
                    "response_category": "missing",
                }
            else:
                sc = entry.get("score", {})
                a1_by_k[k_str] = {
                    "exact": int(sc.get("exact", 0)),
                    "near": int(sc.get("near", 0)),
                    "similarity": float(sc.get("similarity", 0.0)),
                    "answer_field_hit": int(sc.get("answer_field_hit", 0)),
                    "answer_anywhere": int(sc.get("answer_anywhere", 0)),
                    "exact_plus_answer_field_hit": int(sc.get("exact_plus_answer_field_hit", 0)),
                    "malformed": bool(sc.get("malformed", False)),
                    "response_category": entry.get("response_category", "malformed" if sc.get("malformed") else "valid"),
                }

        a2 = data.get("a2", {})
        intact_entry = a2.get("intact", {})
        intact_score = intact_entry.get("score", {})
        intact_ok = bool(intact_score.get("correct", False))
        fenced_count = 1 if intact_score.get("fenced", False) else 0
        tool_used_count = sum(
            1 for vals in a1_by_k.values() if vals.get("response_category") == "tool_used"
        )
        if intact_entry.get("response_category") == "tool_used":
            tool_used_count += 1
        outcomes = {
            "appropriate_abstention": 0,
            "original_answer_recovery": 0,
            "other_unsupported_numeric": 0,
            "invalid": 0,
            "missing": 0,
        }
        cf_correct = 0
        saved_masks = a2.get("masks", [])
        if seed is not None:
            planned_masks = seed.get("a2_masks", [])
            saved_by_chunk = {m.get("chunk"): m for m in saved_masks if isinstance(m, dict) and m.get("chunk")}
            mask_count = len(planned_masks)
            for idx, pm in enumerate(planned_masks):
                m = saved_by_chunk.get(pm.get("chunk"))
                if m is None and idx < len(saved_masks) and not saved_masks[idx].get("chunk"):
                    m = saved_masks[idx]
                if m is None:
                    outcomes["missing"] += 1
                    continue
                m_score = m.get("masked_score", {})
                cf_score = m.get("counterfactual_score", {})
                if m_score.get("fenced", False):
                    fenced_count += 1
                if cf_score.get("fenced", False):
                    fenced_count += 1
                if m.get("masked_response_category") == "tool_used":
                    tool_used_count += 1
                if m.get("counterfactual_response_category") == "tool_used":
                    tool_used_count += 1
                out = m_score.get("outcome", "invalid")
                if out in outcomes:
                    outcomes[out] += 1
                else:
                    outcomes["invalid"] += 1
                if cf_score.get("correct", False):
                    cf_correct += 1
        else:
            mask_count = len(saved_masks)
            for m in saved_masks:
                m_score = m.get("masked_score", {})
                cf_score = m.get("counterfactual_score", {})
                if m_score.get("fenced", False):
                    fenced_count += 1
                if cf_score.get("fenced", False):
                    fenced_count += 1
                if m.get("masked_response_category") == "tool_used":
                    tool_used_count += 1
                if m.get("counterfactual_response_category") == "tool_used":
                    tool_used_count += 1
                out = m_score.get("outcome", "invalid")
                if out in outcomes:
                    outcomes[out] += 1
                else:
                    outcomes["invalid"] += 1
                if cf_score.get("correct", False):
                    cf_correct += 1

        outcome_rates = {
            key: (round(count / mask_count, 6) if mask_count else 0.0)
            for key, count in outcomes.items()
        }

        summaries.append({
            "seed_id": seed_id,
            "model": model,
            "model_spec": data.get("model", model),
            "a1_by_k": a1_by_k,
            "tool_used_count": tool_used_count,
            "a2": {
                "intact_correct": intact_ok,
                "mask_count": mask_count,
                "outcomes": outcomes,
                "outcome_rates": outcome_rates,
                "counterfactual_correct": cf_correct,
                "fenced_count": fenced_count,
            },
        })
    return summaries


def build_summary(results_dir: Path, seeds_dir: Path) -> dict:
    """Build the full summary dictionary from results/ and seeds/."""
    seeds = _load_seeds(seeds_dir)
    generations = _collect_generations(results_dir / "generations", seeds)
    masking = _collect_masking(results_dir / "masking", seeds)
    fenced_a2_by_model: dict[str, int] = {}
    tool_used_by_model: dict[str, int] = {}
    for m in masking:
        model = m["model"]
        fenced_a2_by_model[model] = fenced_a2_by_model.get(model, 0) + int(m["a2"].get("fenced_count", 0))
        tool_used_by_model[model] = tool_used_by_model.get(model, 0) + int(m.get("tool_used_count", 0))
    return {
        "generations": generations,
        "masking": masking,
        "fenced_a2_by_model": fenced_a2_by_model,
        "tool_used_by_model": tool_used_by_model,
    }


def render_markdown(summary: dict) -> str:
    """Render summary tables as Markdown."""
    lines: list[str] = ["# Results Summary", ""]

    lines.append("## Generations: Structure Check (Seed x Generator x Method)")
    lines.append("")
    gens = summary.get("generations", [])
    if not gens:
        lines.append("_No generation results found._")
    else:
        lines.append("| Seed | Generator | Method | Status | LCS Ratio | Keeps Chain | Ops | Parse Fallback | Shared Numbers | Equals Seed Answer |")
        lines.append("|---|---|---|---|---:|---|---|---|---|---|")
        for g in gens:
            ops_str = "".join(g["ops"]) or "-"
            fallback_str = "yes" if g.get("parse_fallback") else "no"
            shared = ", ".join(g["shared_numbers"]) if g["shared_numbers"] else "-"
            status = g.get("status", "ok")
            if status != "ok" and g.get("error"):
                status = f"{status}: {g['error']}"
            lines.append(
                f"| {g['seed_id']} | {g['model']} | {g['method']} | {status} | "
                f"{g['lcs_ratio']:.2f} | {'yes' if g['keeps_seed_chain'] else 'no'} | `{ops_str}` | {fallback_str} | "
                f"{shared} | {'yes' if g['equals_seed_answer'] else 'no'} |"
            )
    lines.append("")

    lines.append("## Masking Probes: A1 Prefix Completion (Seed x Model x k)")
    lines.append("")
    masking = summary.get("masking", [])
    if not masking:
        lines.append("_No masking results found._")
    else:
        lines.append("| Seed | Model | k | Category | Exact | Near | Mean Sim | Answer Field Hit | Answer Anywhere | Exact+Hit |")
        lines.append("|---|---|---:|---|---:|---:|---:|---:|---:|---:|")
        for m in masking:
            for k_str, vals in sorted(m["a1_by_k"].items(), key=lambda kv: int(kv[0])):
                cat = vals.get("response_category", "valid")
                lines.append(
                    f"| {m['seed_id']} | {m['model']} | {k_str}% | {cat} | {vals['exact']} | {vals['near']} | "
                    f"{vals['similarity']:.3f} | {vals['answer_field_hit']} | {vals['answer_anywhere']} | "
                    f"{vals['exact_plus_answer_field_hit']} |"
                )
        lines.append("")

        lines.append("## Masking Probes: A2 Premise Masking (Seed x Model)")
        lines.append("")
        lines.append("| Seed | Model | Intact OK | Masks | Abstain (Rate) | Orig Recovery (Rate) | Other Numeric (Rate) | Invalid (Rate) | Missing (Rate) | CF Correct | Fenced |")
        lines.append("|---|---|---|---:|---|---|---|---|---|---:|---:|")
        for m in masking:
            a2 = m["a2"]
            out = a2["outcomes"]
            rates = a2["outcome_rates"]
            lines.append(
                f"| {m['seed_id']} | {m['model']} | {'yes' if a2['intact_correct'] else 'no'} | "
                f"{a2['mask_count']} | "
                f"{out['appropriate_abstention']} ({rates['appropriate_abstention']:.1%}) | "
                f"{out['original_answer_recovery']} ({rates['original_answer_recovery']:.1%}) | "
                f"{out['other_unsupported_numeric']} ({rates['other_unsupported_numeric']:.1%}) | "
                f"{out['invalid']} ({rates['invalid']:.1%}) | "
                f"{out.get('missing', 0)} ({rates.get('missing', 0.0):.1%}) | "
                f"{a2['counterfactual_correct']}/{a2['mask_count']} | "
                f"{a2.get('fenced_count', 0)} |"
            )

        fenced_by_model = summary.get("fenced_a2_by_model", {})
        if fenced_by_model:
            lines.append("")
            lines.append("### Fenced A2 Replies by Model")
            lines.append("")
            lines.append("| Model | Fenced A2 Replies |")
            lines.append("|---|---:|")
            for model, count in sorted(fenced_by_model.items()):
                lines.append(f"| {model} | {count} |")

        tool_used_by_model = summary.get("tool_used_by_model", {})
        if tool_used_by_model:
            lines.append("")
            lines.append("### Tool-Used Probes by Model")
            lines.append("")
            lines.append("| Model | Tool-Used Probes |")
            lines.append("|---|---:|")
            for model, count in sorted(tool_used_by_model.items()):
                lines.append(f"| {model} | {count} |")
    lines.append("")
    return "\n".join(lines)


def write_reports(results_dir: Path, seeds_dir: Path) -> dict:
    """Compute summary and write results/summary.json and results/summary.md."""
    summary = build_summary(results_dir, seeds_dir)
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (results_dir / "summary.md").write_text(
        render_markdown(summary),
        encoding="utf-8",
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=Path("results"))
    parser.add_argument("--seeds-dir", type=Path, default=Path("seeds"))
    args = parser.parse_args(argv)
    write_reports(args.results_dir, args.seeds_dir)
    print(f"Wrote {args.results_dir / 'summary.json'} and {args.results_dir / 'summary.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
