#!/usr/bin/env python3
"""Score the solve-probe JSONL and render the pilot report."""

from __future__ import annotations

from collections import Counter
import json
from random import Random
from statistics import mean

from solve_probe import (
    ARCHIVE_NAME, RUN2_SAMPLES, RUN2_SOLVERS, RUN2_TASK, parse_final_answer, run2_cells,
    select_run2_items, CONDITIONS, GOLD_MODEL, LOCAL_SETTINGS, OUTPUT, PILOT_ITEMS, PILOT_MODEL,
    SAMPLES, SEED_BASE, SOLVERS, build_prompt, cost_estimate, generator_number,
    gold_status, load_inputs, local_key, parse_answer, read_jsonl,
)
from models import adapter_metadata

BOOTSTRAP_SEED = 271828
RESAMPLES = 2000
GROUPS = ("seed", "kept", "changed", "disputed")
METHODS = ("paraphrase", "template", "back-translation", "evolve-deeper",
           "inspired-new", "format-change", "code-task")


def bootstrap(kept, changed, *, seed=BOOTSTRAP_SEED, resamples=RESAMPLES):
    """Percentile interval with shared variant draws and paired sample slots."""
    if not kept or not changed:
        return None
    rng = Random(seed)

    def draws(group):
        variants = rng.choices(group, k=len(group))
        effects = []
        for variant in variants:
            for outcomes in variant.values():
                paired = [a - b for a, b in zip(outcomes["C1"], outcomes["C2"])]
                effects.extend(rng.choices(paired, k=len(paired)))
        return mean(effects)

    contrasts = [draws(kept) - draws(changed) for _ in range(resamples)]
    ordered = sorted(contrasts)

    def percentile(p):
        index = p * (len(ordered) - 1)
        low = int(index)
        high = min(low + 1, len(ordered) - 1)
        return ordered[low] + (index - low) * (ordered[high] - ordered[low])

    return [percentile(0.025), percentile(0.975)]


def count_copies(replies, items, seeds):
    copies = eligible = 0
    for row in replies:
        item = items[row["item"]]
        seed_answer = seeds[item["seed_id"]]["gold_answer"]
        if row["condition"] == "C1" and item["group"] != "seed" and item["gold"] != seed_answer:
            eligible += 1
            copies += row["answer"] == seed_answer
    return {"copies": copies, "eligible": eligible}


def scored_items(items, gold_rows):
    variants = {key for key, item in items.items() if item["group"] != "seed"}
    if len(gold_rows) != len(variants) or {r["item"] for r in gold_rows} != variants:
        raise ValueError("Expected exactly one independent gold call per variant")
    scored = {key: item for key, item in items.items() if item["group"] == "seed"}
    excluded = []
    for row in gold_rows:
        item = items[row["item"]]
        if (row["model"] != GOLD_MODEL or
                row["prompt"] != build_prompt(item, "C0", {}, {}) or
                row["generator_answer"] != item["generator_answer"]):
            raise ValueError(f"Mismatched gold call for {row['item']}")
        number = generator_number(item)
        status = gold_status(number, row["answer"])
        if status == "agree":
            scored[row["item"]] = {**item, "gold": number}
        else:
            if number is None:
                status = "no numeric generator answer"
            excluded.append({
                "item": row["item"], "group": item["group"], "status": status,
                "generator_answer": item["generator_answer"],
                "independent_answer": row["answer"], "error": row["error"],
            })
    return scored, excluded


def cell(rows, items):
    correct = sum(row["answer"] == items[row["item"]]["gold"] for row in rows)
    return {
        "correct": correct,
        "calls": len(rows),
        "invalid": sum(row["answer"] is None for row in rows),
        "accuracy": correct / len(rows) if rows else None,
    }


def difference(first, second):
    return None if first is None or second is None else first - second


def row_of_cells(rows, items, keys, seed_cold):
    selected = [row for row in rows if row["item"] in keys]
    cells = {c: cell([row for row in selected if row["condition"] == c], items) for c in CONDITIONS}
    cold, exposed, unrelated = (cells[c]["accuracy"] for c in CONDITIONS)
    return {
        "items": len(keys), **cells, "seed_cold_baseline": seed_cold,
        "cold_vs_seed": difference(cold, seed_cold),
        "G": difference(exposed, cold), "S": difference(exposed, unrelated),
        "cold_ceiling": cold is not None and cold >= 0.9,
    }


def summarize(seeds, items, unrelated, local_rows, gold_rows, calibration):
    scored, excluded = scored_items(items, gold_rows)
    model_names = [f"ollama:{model}" for model in SOLVERS]
    lookup = {local_key(row): row for row in local_rows}
    expected = {
        (model, key, condition, sample)
        for model in model_names for key in items for condition in CONDITIONS for sample in range(SAMPLES)
    }
    if len(lookup) != len(local_rows) or set(lookup) != expected:
        raise ValueError(f"Grid mismatch: {len(expected - set(lookup))} missing and "
                         f"{len(set(lookup) - expected)} unexpected calls")
    for (model, key, condition, sample), row in lookup.items():
        settings = adapter_metadata(model, seed=SEED_BASE + sample, **LOCAL_SETTINGS)
        settings.pop("url")
        if row["settings"] != settings or row["prompt"] != build_prompt(items[key], condition, seeds, unrelated):
            raise ValueError(f"Mismatched prompt or settings for {(model, key, condition, sample)}")
    for row in local_rows + gold_rows + calibration:
        expected_answer = None if row["error"] or row["tool_events"] else parse_answer(row["text"])
        if row["answer"] != expected_answer:
            raise ValueError(f"Mismatched parsed answer for {row['item']}")

    def detail(rows):
        return {
            "calls": len(rows),
            "invalid": sum(row["answer"] is None for row in rows),
            "errors": dict(Counter(row["error"] for row in rows if row["error"])),
            "stops": dict(Counter(row["stop_reason"] for row in rows)),
        }

    result = {
        "preflight": cost_estimate(items),
        "local_settings": LOCAL_SETTINGS,
        "sample_seeds": list(range(SEED_BASE, SEED_BASE + SAMPLES)),
        "unrelated": {key: unrelated[key] for key in ("row", "pinned_revision", "source_url")},
        "bootstrap": {"rng_seed": BOOTSTRAP_SEED, "resamples": RESAMPLES},
        "calibration": detail(calibration),
        "structured_pilot": detail([
            row for row in local_rows
            if row["model"] == f"ollama:{PILOT_MODEL}" and row["item"] in PILOT_ITEMS
        ]),
        "gold": {"model": GOLD_MODEL, **detail(gold_rows), "excluded": excluded,
                 "accepted_variants": sum(item["group"] != "seed" for item in scored.values()),
                 "status_counts": dict(Counter([row["status"] for row in excluded] +
                     ["accepted"] * (len(gold_rows) - len(excluded))))},
        "groups_before_gold_check": dict(Counter(item["group"] for item in items.values())),
        "calls": {},
        "by_group": {},
        "by_method": {},
        "by_seed": {},
        "copies": {},
        "contrasts": {},
    }
    for model in model_names:
        selected = [row for row in local_rows if row["model"] == model]
        result["calls"][model] = {
            **detail(selected),
            "scored": detail([row for row in selected if row["item"] in scored]),
            "tokens": dict(sum_usage(row.get("usage", {}) for row in selected)),
        }
    result["gold"]["tokens"] = dict(sum_usage(
        event.get("usage", {}) for row in gold_rows for event in row["events"]
    ))
    for model in [*model_names, "pooled"]:
        included_models = model_names if model == "pooled" else [model]
        rows = [row for row in local_rows if row["model"] in included_models and row["item"] in scored]
        seed_cold = cell([row for row in rows if row["condition"] == "C0" and
                          scored[row["item"]]["group"] == "seed"], scored)["accuracy"]
        groups = {
            group: row_of_cells(rows, scored, {key for key in scored if scored[key]["group"] == group}, seed_cold)
            for group in GROUPS
        }
        result["by_group"][model] = groups
        seed_baselines = {
            seed: cell([row for row in rows if row["item"] == seed and row["condition"] == "C0"], scored)["accuracy"]
            for seed in seeds
        }
        result["by_method"][model] = {}
        for method in METHODS:
            keys = {key for key, item in scored.items() if item["method"] == method}
            baseline = mean(seed_baselines[scored[key]["seed_id"]] for key in sorted(keys)) if keys else None
            result["by_method"][model][method] = row_of_cells(rows, scored, keys, baseline)
        result["by_seed"][model] = {}
        for seed, baseline in seed_baselines.items():
            result["by_seed"][model][seed] = {
                group: row_of_cells(rows, scored, {key for key, item in scored.items()
                    if item["group"] == group and item["seed_id"] == seed}, baseline)
                for group in GROUPS
            }
        result["copies"][model] = count_copies(rows, scored, seeds)

        def outcomes(group):
            return [
                {solver: {condition: [
                    lookup[(solver, key, condition, sample)]["answer"] == item["gold"]
                    for sample in range(SAMPLES)
                ] for condition in ("C1", "C2")} for solver in included_models}
                for key, item in scored.items() if item["group"] == group
            ]

        result["contrasts"][model] = {
            "estimate": difference(groups["kept"]["S"], groups["changed"]["S"]),
            "interval_95": bootstrap(outcomes("kept"), outcomes("changed")),
            "kept_items": groups["kept"]["items"], "changed_items": groups["changed"]["items"],
        }
    return result


def sum_usage(usages):
    total = Counter()
    for usage in usages:
        total.update(usage)
    return total


def rate(value):
    return "—" if value is None else f"{value:.0%}"


def pp(value):
    return "—" if value is None else f"{100 * value:+.1f}"


def fmt_cell(cell):
    if not cell["calls"]:
        return "—"
    return f"{cell['correct']}/{cell['calls']} ({rate(cell['accuracy'])})"


def table(by_category, title, label):
    lines = [
        f"## {title}", "",
        f"| Model | {label} | Items | C0 correct | C1 correct | C2 correct | C0 vs. seed (pp) | G (pp) | S (pp) | Cold ≥90% |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for model, categories in by_category.items():
        for category, entry in categories.items():
            values = [fmt_cell(entry[c]) for c in CONDITIONS]
            deltas = [pp(entry[k]) for k in ("cold_vs_seed", "G", "S")]
            flag = "Yes" if entry["cold_ceiling"] else "—"
            lines.append("| " + " | ".join([model.removeprefix("ollama:"), category, str(entry["items"]),
                                              *values, *deltas, flag]) + " |")
    return lines


def markdown(result):
    gold = result["gold"]
    preflight = result["preflight"]
    calibration = result["calibration"]
    pilot = result["structured_pilot"]
    unrelated = result["unrelated"]
    groups = result["by_group"]["pooled"]
    methods = result["by_method"]["pooled"]
    below_seed = [method for method in METHODS if
                  methods[method]["cold_vs_seed"] is not None and methods[method]["cold_vs_seed"] < 0]
    at_seed_or_higher = [method for method in METHODS if
                         methods[method]["cold_vs_seed"] is not None and methods[method]["cold_vs_seed"] >= 0]
    pooled_contrast = result["contrasts"]["pooled"]
    interval = pooled_contrast["interval_95"]
    contrast_sentence = (
        f"The pooled specific-gain contrast was {pp(pooled_contrast['estimate'])} percentage points "
        f"(95% bootstrap interval [{pp(interval[0])}, {pp(interval[1])}]). "
        if interval else "The pooled specific-gain contrast was unavailable. "
    )
    calibration_sentence = (
        f"The unconstrained four-item Gemma pilot returned {calibration['calls'] - calibration['invalid']}/"
        f"{calibration['calls']} valid replies and is kept as calibration. " if calibration["calls"] else ""
    )
    lines = [
        "# Solve probe", "",
        f"C0 presented the problem alone. C1 added its own seed and gold worked solution. "
        f"C2 used the same framing with [GSM8K test row {unrelated['row']}]({unrelated['source_url']}) "
        "(zero-based, 107 words, three rate × time products with signed addition). "
        "C1 on a seed presented the target and its answer as the example.", "",
        "Each model had five samples per item and condition at temperature 0.7 with `think: false`, "
        "a 256-token cap, and Ollama sampling seeds 20,261,220–20,261,224. The prompt requested brief working "
        "and a numeric JSON reply. Ollama constrained the scored run to the response schema. "
        "The parser rejects strings, grouping commas, fences, duplicate or extra keys, and non-finite numbers. "
        "Invalid or failed replies count as wrong.", "",
        f"Preflight estimated {preflight['local_total']:,} local grid calls "
        f"({preflight['local_per_model']} per model) and {preflight['codex_total']} tool-disabled "
        "Codex gold calls. The local calls incurred no hosted API charge. Codex dollar cost was unavailable.", "",
        f"{calibration_sentence}The structured four-item pilot returned {pilot['calls'] - pilot['invalid']}/"
        f"{pilot['calls']} valid replies and is included in the grid.", "",
        f"Independent gold validation accepted {gold['accepted_variants']}/{gold['calls']} variants. "
        "Multiple-choice letters were resolved to the numeric value of the matching option in the problem. "
        "The disputed group has zero scoreable variants because its sole item had a function-valued gold.", "",
        "G = C1 − C0 and S = C1 − C2. Differences are percentage points (pp), computed before rounding. "
        "Pooled entries weight each included reply equally. The group table uses the combined seed cold baseline. "
        "The method table weights each seed’s cold accuracy by the number of scored variants it contributed "
        "to the method. Accuracy denominators include invalid replies.", "",
        *table(result["by_group"], "Accuracy and gains by step group", "Group"), "",
        *table(result["by_method"], "Accuracy and gains by method", "Method"), "",
        "## Cold comparisons within each seed family", "",
        "| Model | Seed | Seed C0 | Kept C0 | Changed C0 | Disputed C0 |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for model, families in result["by_seed"].items():
        for seed, group_cells in families.items():
            cells = [fmt_cell(group_cells[group]["C0"]) for group in GROUPS]
            lines.append("| " + " | ".join([model.removeprefix("ollama:"), seed, *cells]) + " |")
    lines.extend([
        "", "## Specific gain contrast and answer copying", "",
        "The 95% percentile intervals use 2,000 bootstrap resamples with RNG seed 271828. Each draw "
        "resamples whole variants within each group and paired C1/C2 sample slots within each "
        "variant and model. Pooled draws use the same variant draw for all five fixed models.", "",
        "Copies count C1 replies equal to the seed answer among gold-validated variants whose own answer differs. "
        "The denominator includes invalid replies.", "",
        "| Model | Kept items | Changed items | S(kept) − S(changed) (pp) | 95% interval (pp) | Seed-answer copies |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for model, contrast in result["contrasts"].items():
        interval = contrast["interval_95"]
        bounds = f"[{pp(interval[0])}, {pp(interval[1])}]" if interval else "—"
        copy = result["copies"][model]
        lines.append(f"| {model.removeprefix('ollama:')} | {contrast['kept_items']} | {contrast['changed_items']} "
                     f"| {pp(contrast['estimate'])} | {bounds} | {copy['copies']}/{copy['eligible']} |")
    lines.extend([
        "", "## Calls and invalid replies", "",
        "| Model | Grid calls | Invalid in grid | Scored calls | Invalid in scored calls |",
        "|---|---:|---:|---:|---:|",
    ])
    for model, counts in result["calls"].items():
        lines.append(f"| {model.removeprefix('ollama:')} | {counts['calls']} | {counts['invalid']} "
                     f"| {counts['scored']['calls']} | {counts['scored']['invalid']} |")
    lines.append(f"| {gold['model']} (gold validation) | {gold['calls']} | {gold['invalid']} | — | — |")
    lines.extend(["", "## Gold disagreements and exclusions", ""])
    if not any(row["status"] == "disagree" for row in gold["excluded"]):
        lines.append("No numeric gold disagreements.")
    for row in gold["excluded"]:
        generator = row["generator_answer"]
        if isinstance(generator, str) and generator.startswith("def "):
            generator = "function implementation"
        lines.append(f"- `{row['item']}` — {row['status']}. Generator `{generator}` and independent "
                     f"reply `{row['independent_answer']}`.")
    lines.extend([
        "", "## What this pilot can and cannot say", "",
        f"Across the five models, the cold seed accuracy was {rate(groups['seed']['C0']['accuracy'])}. "
        f"The methods below their matched seed baselines were {', '.join(below_seed) or 'none'}. "
        f"The methods at or above their matched seed baselines were {', '.join(at_seed_or_higher) or 'none'}. "
        "Each model has only ten cold seed replies across two related problems, and several variants "
        "share arithmetic and answers. These data cannot establish a model’s general capability limit.", "",
        "In-context exposure is a proxy for training exposure. Q2 compares the benefit of seeing the seed "
        "with the benefit of seeing one unrelated worked example. "
        f"{contrast_sentence}The pilot cannot settle whether sharing steps causes larger gains. "
        f"It has {groups['kept']['items']} kept and {groups['changed']['items']} changed "
        "scored variants, and every changed variant came from inspired-new. The protocol, seed family, or "
        "method can influence those gains. Cells flagged at 90% cold accuracy or above have little room for "
        "improvement. The bootstrap intervals describe variation within this pilot.", "",
        "An exact seed answer on a different-answer variant is direct evidence of seed-result copying under the "
        "answer-copy criterion. An answer-only reply cannot establish the model’s internal steps. "
        "Function-output tasks with a printed numeric example were excluded because a numeric reply "
        "cannot validate the requested implementation.", "",
    ])
    return "\n".join(lines)


GROUP_LABELS = {"seed": "seed", "kept": "kept, new numbers", "changed": "changed", "disputed": "disputed"}
SUFFIX = {"codex:gpt-6.2-sol": " (generated variants)", "gemini:Gemini Neon (Medium)": " (generated variants)"}


def summarize_r2(seeds, items, unrelated, rows, gold_rows):
    scored, excluded = scored_items(items, gold_rows)
    chosen = select_run2_items(scored, seeds)
    lookup = {local_key(row): row for row in rows}
    expected = set(run2_cells(chosen, False))
    if len(lookup) != len(rows) or set(lookup) != expected:
        raise ValueError(f"Run 2 grid mismatch: {len(expected - set(lookup))} missing, "
                         f"{len(set(lookup) - expected)} unexpected")
    for (model, key, condition, _), row in lookup.items():
        if row["prompt"] != build_prompt(chosen[key], condition, seeds, unrelated, RUN2_TASK):
            raise ValueError(f"Mismatched prompt for {key} {condition}")
        if row["answer"] != (None if row["error"] or row["tool_events"] else parse_final_answer(row["text"])):
            raise ValueError(f"Mismatched parsed answer for {key} {condition}")
    result = {"items": {key: {"group": item["group"], "method": item["method"], "seed_id": item["seed_id"],
                              "gold": item["gold"]} for key, item in chosen.items()},
              "calls": {}, "by_group": {}, "by_method": {}, "by_seed": {}, "copies": {}, "contrasts": {}}
    models = list(RUN2_SOLVERS)
    for model in models:
        selected = [r for r in rows if r["model"] == model]
        result["calls"][model] = {
            "calls": len(selected), "invalid": sum(r["answer"] is None for r in selected),
            "errors": dict(Counter(r["error"] for r in selected if r["error"])),
            "tool_events": sum(bool(r["tool_events"]) for r in selected),
            "mean_seconds": mean(r["seconds"] for r in selected),
        }
    for model in [*models, "pooled"]:
        included = models if model == "pooled" else [model]
        sel = [r for r in rows if r["model"] in included]
        seed_cold = cell([r for r in sel if r["condition"] == "C0" and chosen[r["item"]]["group"] == "seed"],
                         chosen)["accuracy"]
        groups = {g: row_of_cells(sel, chosen, {k for k, i in chosen.items() if i["group"] == g}, seed_cold)
                  for g in GROUPS}
        result["by_group"][model] = groups
        baselines = {sd: cell([r for r in sel if r["item"] == sd and r["condition"] == "C0"], chosen)["accuracy"]
                     for sd in seeds}
        result["by_method"][model] = {}
        for method in METHODS:
            keys = {k for k, i in chosen.items() if i["method"] == method}
            if keys:
                base = mean(baselines[chosen[k]["seed_id"]] for k in sorted(keys))
                result["by_method"][model][method] = row_of_cells(sel, chosen, keys, base)
        result["by_seed"][model] = {sd: {g: row_of_cells(sel, chosen, {k for k, i in chosen.items()
            if i["group"] == g and i["seed_id"] == sd}, b) for g in GROUPS} for sd, b in baselines.items()}
        result["copies"][model] = count_copies(sel, chosen, seeds)

        def outcomes(group):
            return [{m: {c: [lookup[(m, key, c, n)]["answer"] == item["gold"] for n in range(RUN2_SAMPLES)]
                         for c in ("C1", "C2")} for m in included}
                    for key, item in chosen.items() if item["group"] == group]

        result["contrasts"][model] = {
            "estimate": difference(groups["kept"]["S"], groups["changed"]["S"]),
            "interval_95": bootstrap(outcomes("kept"), outcomes("changed")),
            "kept_items": groups["kept"]["items"], "changed_items": groups["changed"]["items"],
        }
    return result


def run1_section(r1):
    pooled = {"pooled": r1["by_group"]["pooled"]}
    lines = [
        "# Run 1: local models, answer only, no working allowed", "",
        "Five local Ollama models (gemma3:1b, qwen3.5:9b, gemma4:26b, qwen3.6:27b, glm-4.7-flash) solved both seeds "
        "and the 25 gold-validated variants (of 28 generated), five samples per item and condition. The reply format was an Ollama JSON "
        'schema `{"answer": number}` with `think: false` and a 256-token cap, so the models could not show working. '
        "Run 1 is invalid for the main question: cold accuracy was "
        f"{rate(r1['by_group']['pooled']['seed']['C0']['accuracy'])} for every model on both seeds. Its C1 gains "
        "came only from variants whose answer equals the seed answer (paraphrase, back-translation, format-change, "
        "numeric code-task), which is answer copying. Template variants (same steps, new numbers) scored 0% even "
        "with the seed shown. The raw rows and full tables are in "
        f"`{ARCHIVE_NAME}/`.", "",
        *table(pooled, "Run 1 pooled accuracy by step group", "Group"), "",
        *table({"pooled": r1["by_method"]["pooled"]}, "Run 1 pooled accuracy by method", "Method"), "",
    ]
    return lines


def secs(value):
    return f"{value:.1f}"


def markdown_r2(result, r1):
    models = list(RUN2_SOLVERS)
    pooled = result["by_group"]["pooled"]
    lines = [
        "# Solve probe, Run 2: cloud models, working shown", "",
        "Solvers: codex gpt-6.2-sol, codex gpt-6.3-astra (tool-disabled Codex adapter), Gemini Hydrogen (Medium) "
        "and Gemini Neon (Medium) (Gemini CLI). No Claude model and no local model was a solver. "
        "gpt-6.2-sol and Gemini Neon generated the variants, so they may be familiar with the items. "
        "The Gemini CLI cannot disable or show tools, so Gemini tool use is unobserved. "
        "The CLI lists these models without the `4` used in the study notes; the CLI labels are used.", "",
        "The prompt asks for step-by-step working and a last line exactly `Final answer: <number>`. Only the last "
        "such line is parsed. A number with optional thousands commas and an optional single trailing unit word is "
        "accepted. Anything else is invalid, and invalid counts as wrong. No JSON schema is used.", "",
        "Items are both seeds plus only those gold-validated variants whose accepted answer differs from their "
        f"seed's answer ({len(result['items'])} items: {sum(i['group'] == 'kept' for i in result['items'].values())} "
        f"kept with new numbers, {sum(i['group'] == 'changed' for i in result['items'].values())} changed, "
        f"{sum(i['group'] == 'disputed' for i in result['items'].values())} disputed, 2 seeds). Conditions are C0 cold, "
        "C1 own seed with its gold worked solution, C2 the same unrelated GSM8K example as in Run 1. Two samples per "
        "cell. G = C1 − C0, S = C1 − C2, in percentage points. Accuracy denominators include invalid replies.", "",
    ]

    def relabel(rows_):
        return {m: {GROUP_LABELS.get(k, k): v for k, v in cats.items()} for m, cats in rows_.items()}

    lines += [*table(relabel(result["by_group"]), "Run 2 accuracy and gains by group", "Group"), "",
              *table(result["by_method"], "Run 2 accuracy and gains by method", "Method"), "",
              "## Run 2 cold accuracy within each seed family", "",
              "| Model | Seed | Seed C0 | Kept, new numbers C0 | Changed C0 | Disputed C0 |", "|---|---|---:|---:|---:|---:|"]
    for model, fams in result["by_seed"].items():
        for seed, gc in fams.items():
            lines.append("| " + " | ".join([model, seed, *(fmt_cell(gc[g]["C0"]) for g in GROUPS)]) + " |")
    lines += ["", "## Q1: cold accuracy of each method against the seed", "",
              "The matched seed baseline weights each seed's cold accuracy by the variants it contributed.", "",
              "| Model | Method | Cold | Matched seed cold | Difference (pp) | Cold ≥90% |", "|---|---|---:|---:|---:|:---:|"]
    for model, methods in result["by_method"].items():
        for method, e in methods.items():
            lines.append(f"| {model} | {method} | {fmt_cell(e['C0'])} | {rate(e['seed_cold_baseline'])} "
                         f"| {pp(e['cold_vs_seed'])} | {'Yes' if e['cold_ceiling'] else '—'} |")
    lines += ["", "## Specific gain contrast and answer copying", "",
              "The 95% percentile interval uses 2,000 bootstrap resamples with RNG seed 271828, resampling whole "
              "variants within each group and paired C1/C2 sample slots within each variant and model. "
              "Copies count C1 replies equal to the seed answer on variants whose own answer differs; "
              "the denominator includes invalid replies.", "",
              "| Model | Kept items | Changed items | S(kept) − S(changed) (pp) | 95% interval (pp) | Seed-answer copies |",
              "|---|---:|---:|---:|---:|---:|"]
    for model, c in result["contrasts"].items():
        iv = c["interval_95"]
        bounds = f"[{pp(iv[0])}, {pp(iv[1])}]" if iv else "—"
        cp = result["copies"][model]
        lines.append(f"| {model} | {c['kept_items']} | {c['changed_items']} | {pp(c['estimate'])} | {bounds} "
                     f"| {cp['copies']}/{cp['eligible']} |")
    lines += ["", "## Calls, invalid replies and time", "",
              "| Model | Calls | Invalid | Call errors | Tool events (Codex only) | Mean seconds per call |",
              "|---|---:|---:|---:|---:|---:|"]
    for model, c in result["calls"].items():
        lines.append(f"| {model}{SUFFIX.get(model, '')} | {c['calls']} | {c['invalid']} | {sum(c['errors'].values())} "
                     f"| {c['tool_events'] if model.startswith('codex') else 'unobserved'} | {secs(c['mean_seconds'])} |")
    ceilings = [f"{m} {g}" for m, gs in result["by_group"].items() for g, e in gs.items()
                if e["cold_ceiling"] and e["items"]]
    lines += ["", *run1_section(r1), "# What Run 1 and Run 2 can and cannot say", "",
              "Run 1 cannot answer the main question: with no room for working, every model scored 0% cold on both "
              "seeds, so its gains measure answer copying, not problem solving.", "",
              f"Run 2 ceiling cells (cold accuracy ≥ 90%): {', '.join(ceilings) or 'none'}. "
              "A cell at the ceiling has little room for any exposure gain, so G and S there are bounded by that.", "",
              f"Run 2 is small: 4 models, {len(result['items'])} items, 2 samples per cell, and only "
              f"{pooled['kept']['items']} kept and {pooled['changed']['items']} changed items. "
              "The two seeds are related problems, and the variants share structure with them. "
              "These data cannot establish a model's general capability limit, and the bootstrap interval describes "
              "variation within this small sample only.", "",
              "In-context exposure (showing the seed) is a proxy for training exposure, not a measure of it.", "",
              "gpt-6.2-sol and Gemini Neon generated the variants, so they may be more familiar with them than the "
              "other two solvers. The Gemini CLI cannot disable or show tools, so Gemini results cannot rule out "
              "tool or search use.", ""]
    return "\n".join(lines)


def main():
    seeds, items, unrelated = load_inputs()
    archive = OUTPUT / ARCHIVE_NAME
    r1 = json.loads((archive / "summary.json").read_text(encoding="utf-8"))
    result = summarize_r2(seeds, items, unrelated, read_jsonl(OUTPUT / "raw-r2.jsonl"),
                          read_jsonl(OUTPUT / "gold.jsonl"))
    (OUTPUT / "summary.json").write_text(json.dumps({"run2": result, "run1": ARCHIVE_NAME + "/summary.json"},
                                                    indent=2) + "\n", encoding="utf-8")
    (OUTPUT / "summary.md").write_text(markdown_r2(result, r1), encoding="utf-8")


if __name__ == "__main__":
    main()
