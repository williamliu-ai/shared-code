#!/usr/bin/env python3
"""Run the cold, seed-exposed, and unrelated-example solve probe."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import math
from pathlib import Path
import re

import models

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "results" / "solve_probe"
SOLVERS = ("gemma3:1b", "qwen3.5:9b", "gemma4:26b", "qwen3.6:27b", "glm-4.7-flash")
GOLD_MODEL = "codex:gpt-6.3-astra"
CONDITIONS = ("C0", "C1", "C2")
SAMPLES = 5
SEED_BASE = 20_261_220
ANSWER_SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "number"}},
    "required": ["answer"],
    "additionalProperties": False,
}
LOCAL_SETTINGS = {
    "think": False, "temperature": 0.7, "num_predict": 256, "timeout": 1800,
    "json_schema": ANSWER_SCHEMA,
}
ARCHIVE_NAME = "r1-local-answer-only"
RUN1_FILES = ("raw.jsonl", "summary.json", "summary.md")
RUN2_SOLVERS = (
    "codex:gpt-6.2-sol", "codex:gpt-6.3-astra",
    "gemini:Gemini Hydrogen (Medium)", "gemini:Gemini Neon (Medium)",
)
RUN2_SAMPLES = 2
RUN2_WORKERS = 2
RUN2_TIMEOUT = 900
RUN2_TASK = ('Solve the problem. Show your working step by step. End your reply with one final line '
             'exactly in the form "Final answer: <number>".')
PILOT_MODEL = SOLVERS[0]
PILOT_ITEMS = (
    "gsm8k-test-1011",
    "gsm8k-test-1011/codex/paraphrase",
    "tank-control",
    "tank-control/gemini/code-task",
)
TASK = 'Work through the arithmetic briefly before answering. Reply only with a JSON object {"answer": number}. Use a bare JSON number, with no thousands separators, units, or Markdown.'


def label_group(first, second):
    keeps = {"SAME", "SAME_PLUS"}
    if first in keeps and second in keeps:
        return "kept"
    if first not in keeps and second not in keeps:
        return "changed"
    return "disputed"


def generator_number(item):
    answer = item["generator_answer"]
    if type(answer) in (int, float):
        return answer
    if item["method"] == "format-change" and isinstance(answer, str):
        label = re.fullmatch(r"([A-Z])(?:[.)] (.+))?", answer)
        if label:
            options = re.findall(rf"^{label[1]}[.)] ([^\n]+)$", item["text"], re.MULTILINE)
            if len(options) == 1 and (label[2] is None or label[2] == options[0]):
                numeric = re.fullmatch(r"(\d+(?:,\d{3})*)(?: (?:gallons|liters))?", options[0])
                if numeric:
                    return int(numeric[1].replace(",", ""))
    return None


def gold_status(generator, independently_solved):
    if generator is None or independently_solved is None:
        return "missing"
    return "agree" if generator == independently_solved else "disagree"


def parse_answer(text):
    # Keeping object pairs lets the exact schema reject duplicate answer keys.
    try:
        pairs = json.loads(text, object_pairs_hook=tuple)
    except (ValueError, RecursionError):
        return None
    if not isinstance(pairs, tuple) or len(pairs) != 1 or pairs[0][0] != "answer":
        return None
    value = pairs[0][1]
    if type(value) is int or (type(value) is float and math.isfinite(value)):
        return value
    return None


FINAL_LINE = re.compile(r"Final answer: ?(-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(?: [A-Za-z]+)?")


def parse_final_answer(text):
    """Parse only the last line starting with "Final answer:"; anything else is invalid."""
    lines = [line.strip() for line in text.splitlines() if line.strip().startswith("Final answer:")]
    match = FINAL_LINE.fullmatch(lines[-1]) if lines else None
    if not match:
        return None
    number = match[1].replace(",", "")
    return float(number) if "." in number else int(number)


def select_run2_items(scored, seeds):
    """Seeds plus variants whose accepted gold differs from their own seed's answer."""
    return {
        key: item for key, item in scored.items()
        if item["group"] == "seed" or item["gold"] != seeds[item["seed_id"]]["gold_answer"]
    }


def archive_run1(output):
    """Move the Run 1 raw rows and summaries into the archive folder; gold and calibration stay."""
    archive = output / ARCHIVE_NAME
    present = [name for name in RUN1_FILES if (output / name).exists()]
    clashes = [name for name in present if (archive / name).exists()]
    if clashes:
        raise FileExistsError(f"Archive already holds {clashes}")
    archive.mkdir(exist_ok=True)
    for name in present:
        (output / name).rename(archive / name)


def build_prompt(item, condition, seeds, unrelated, task=TASK):
    if condition == "C0":
        return f"{task}\n\nProblem:\n{item['text']}"
    example = seeds[item["seed_id"]] if condition == "C1" else unrelated
    steps = "\n".join(example["gold_solution_steps"])
    return (
        f"{task}\n\nHere is a solved example.\n\nExample problem:\n{example['text']}"
        f"\n\nWorked solution:\n{steps}\nFinal answer: {example['gold_answer']}"
        f"\n\nProblem:\n{item['text']}"
    )


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_inputs():
    seeds = {row["id"]: row for row in map(load_json, sorted((ROOT / "seeds").glob("*.json")))}
    items = {
        key: {"text": row["text"], "seed_id": key, "group": "seed",
              "method": "seed", "gold": row["gold_answer"]}
        for key, row in seeds.items()
    }
    labels = []
    for judge in ("codex", "gemini"):
        rows = load_json(ROOT / "inputs" / f"solve-probe-labels-{judge}.json")
        labels.append({row["id"]: row["label"] for row in rows})
    variant_ids = set()
    for path in sorted((ROOT / "results" / "generations").glob("*/*.json")):
        run = load_json(path)
        seed_id = run["seed_id"]
        generator = run["model"].split(":", 1)[0]
        for row in run["items"]:
            key = f"{seed_id}/{generator}/{row['method']}"
            if key in variant_ids or seed_id not in seeds:
                raise ValueError(f"Unexpected variant {key}")
            variant_ids.add(key)
            items[key] = {
                "text": row["item"], "seed_id": seed_id, "method": row["method"],
                "group": label_group(*(judge[key] for judge in labels)),
                "generator_answer": row["answer"],
            }
    if len(seeds) != 2 or len(variant_ids) != 28 or any(set(judge) != variant_ids for judge in labels):
        raise ValueError("Expected two seeds and 28 variants covered by both judges")
    return seeds, items, load_json(ROOT / "inputs" / "solve-probe-unrelated.json")


def cost_estimate(items):
    return {
        "local_per_model": len(items) * len(CONDITIONS) * SAMPLES,
        "local_total": len(SOLVERS) * len(items) * len(CONDITIONS) * SAMPLES,
        "codex_total": sum(item["group"] != "seed" for item in items.values()),
        "pilot_local": len(PILOT_ITEMS) * len(CONDITIONS) * SAMPLES,
        "local_hosted_api_cost_usd": 0,
        "codex_cost_usd": None,
    }


def read_jsonl(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def local_key(row):
    return tuple(row[field] for field in ("model", "item", "condition", "sample"))


def row_for_call(model, key, prompt, parser=parse_answer, **settings):
    response = models.call(model, prompt, **settings)
    # Provider diagnostics can contain host paths. Keep error class and event
    # summaries alongside the raw reply, with no CLI stderr or request URLs.
    error = response.pop("error")
    if error:
        response["error"] = "tool_used" if response["tool_events"] else response["stop_reason"] or error.split(":", 1)[0]
    else:
        response["error"] = ""
    for field in ("text", "thinking"):
        response[field] = re.sub(
            r'(?i)(?:[/]home[/]|[/]Users[/]|[A-Z]:\\Users\\)[^\s"\x27]+|\bhttps?://[^\s"\x27]+',
            "[redacted]", response[field],
        )
    metadata = models.adapter_metadata(model, **settings)
    metadata.pop("url", None)
    return {
        "model": model, "item": key, "prompt": prompt,
        "settings": metadata, **response,
        "answer": None if error else parser(response["text"]),
    }


def append_rows(path, rows, key_func):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", buffering=1) as output:
        fcntl.flock(output, fcntl.LOCK_EX)
        saved = read_jsonl(path)
        done = {key_func(row) for row in saved}
        if len(done) != len(saved):
            raise ValueError(f"Duplicate calls in {path.name}")
        for row in rows(done):
            output.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
            done.add(key_func(row))
            if len(done) == 1 or len(done) % 25 == 0:
                print(f"{path.name}: {len(done)} calls recorded", flush=True)


def run_gold(items):
    def rows(done):
        pending = [(key, item) for key, item in items.items() if item["group"] != "seed" and key not in done]

        def check(entry):
            key, item = entry
            result = row_for_call(GOLD_MODEL, key, build_prompt(item, "C0", {}, {}))
            result["generator_answer"] = item["generator_answer"]
            return result

        with ThreadPoolExecutor(max_workers=4) as pool:
            yield from pool.map(check, pending)

    append_rows(OUTPUT / "gold.jsonl", rows, lambda row: row["item"])


def run_local(seeds, items, unrelated, stage):
    pilot = stage != "full"
    selected_models = (PILOT_MODEL,) if pilot else SOLVERS
    selected_items = PILOT_ITEMS if pilot else items
    settings = dict(LOCAL_SETTINGS)
    path = OUTPUT / "raw.jsonl"
    if stage == "calibration":
        settings.pop("json_schema")
        path = OUTPUT / "calibration.jsonl"

    def rows(done):
        for model in selected_models:
            for key in selected_items:
                for condition in CONDITIONS:
                    prompt = build_prompt(items[key], condition, seeds, unrelated)
                    for sample in range(SAMPLES):
                        call_id = (f"ollama:{model}", key, condition, sample)
                        if call_id in done:
                            continue
                        row = row_for_call(call_id[0], key, prompt, seed=SEED_BASE + sample, **settings)
                        yield {**row, "condition": condition, "sample": sample}

    append_rows(path, rows, local_key)
    if pilot:
        calls = [row for row in read_jsonl(path) if
                 row["model"] == f"ollama:{PILOT_MODEL}" and row["item"] in PILOT_ITEMS]
        valid = sum(row["answer"] is not None for row in calls)
        print(f"{stage} {PILOT_MODEL}: {valid}/{len(calls)} valid JSON replies", flush=True)


def run2_items():
    from solve_probe_report import scored_items
    seeds, items, unrelated = load_inputs()
    scored, _ = scored_items(items, read_jsonl(OUTPUT / "gold.jsonl"))
    return seeds, select_run2_items(scored, seeds), unrelated


def run2_cells(items, pilot, models_=RUN2_SOLVERS):
    samples = 1 if pilot else RUN2_SAMPLES
    conditions = ("C0",) if pilot else CONDITIONS
    keys = [key for key, item in items.items() if item["group"] == "seed"] if pilot else list(items)
    return [(m, key, c, n) for m in models_ for key in keys for c in conditions for n in range(samples)]


def run_r2(stage, only=None):
    """Run the cloud grid model by model, resumable; stop a model after repeated call failures."""
    seeds, items, unrelated = run2_items()
    path = OUTPUT / "raw-r2.jsonl"
    selected = [only] if only else list(RUN2_SOLVERS)

    def rows(done):
        for model in selected:
            todo = [cell for cell in run2_cells(items, stage == "pilot", (model,)) if cell not in done]
            streak = 0
            with ThreadPoolExecutor(max_workers=RUN2_WORKERS) as pool:
                for start in range(0, len(todo), 4):
                    batch = todo[start:start + 4]
                    results = pool.map(lambda c: row_for_call(
                        c[0], c[1], build_prompt(items[c[1]], c[2], seeds, unrelated, RUN2_TASK),
                        parse_final_answer, timeout=RUN2_TIMEOUT), batch)
                    for (_, _, condition, sample), row in zip(batch, results):
                        yield {**row, "condition": condition, "sample": sample}
                        streak = streak + 1 if row["error"] else 0
                    if streak >= 6:
                        print(f"STOPPING {model}: {streak} consecutive failed calls", flush=True)
                        break

    append_rows(path, rows, local_key)
    for model in selected:
        calls = [r for r in read_jsonl(path) if r["model"] == model]
        if stage == "pilot":
            calls = [r for r in calls if r["condition"] == "C0" and r["sample"] == 0
                     and items[r["item"]]["group"] == "seed"]
        right = sum(r["answer"] == items[r["item"]]["gold"] for r in calls)
        seconds = sum(r["seconds"] for r in calls) / len(calls) if calls else 0
        print(f"{stage} {model}: {right}/{len(calls)} correct, {seconds:.1f} s per call, "
              f"{sum(r['answer'] is None for r in calls)} invalid", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("preflight", "gold", "calibration", "pilot", "full",
                                          "archive-r1", "r2-count", "r2-pilot", "r2-full"))
    parser.add_argument("--model", help="Run 2 stages: only this solver")
    args = parser.parse_args()
    if args.stage == "archive-r1":
        return archive_run1(OUTPUT)
    if args.stage.startswith("r2-"):
        if args.stage == "r2-count":
            print(len(run2_cells(run2_items()[1], False)))
        else:
            run_r2(args.stage.removeprefix("r2-"), args.model)
        return
    args = parser.parse_args()
    seeds, items, unrelated = load_inputs()
    if args.stage == "preflight":
        print(json.dumps(cost_estimate(items), indent=2))
    elif args.stage == "gold":
        run_gold(items)
    else:
        run_local(seeds, items, unrelated, args.stage)


if __name__ == "__main__":
    main()
