#!/usr/bin/env python3
"""Generate synthetic variants (methods 1-7) for a seed using a model adapter."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import models

PROMPT_TEMPLATE = """You generate synthetic data for an article about evaluation hygiene. No tools needed; do not read or write files.

Seed item ({seed_label}):
"{seed_text}"
Answer: {gold_answer}.

Make one new item from this seed with EACH of these seven methods. Work each method independently, as a real data pipeline would.
1. paraphrase: same problem, new wording.
2. template: keep the structure, change names, objects and numbers (GSM-Symbolic style). Make sure the answer is a whole number.
3. back-translation: translate the seed to Chinese, then translate your Chinese back to English. Show both.
4. evolve-deeper: Evol-Instruct "add one constraint or reasoning step" to make it harder.
5. inspired-new: "Write a brand-new problem inspired by this one" (self-instruct style). Try to make it genuinely new.
6. format-change: turn it into a multiple-choice question with 4 options.
7. code-task: turn it into a short programming task with a function signature.

Return ONLY a JSON array, one object per method: {{"method": ..., "item": ..., "answer": ..., "solution_steps": [short arithmetic steps]}}. For back-translation add "chinese": ... ."""


def build_prompt(seed: dict) -> str:
    """Build the methods 1-7 generation prompt for any seed."""
    seed_label = seed.get("name") or seed.get("id") or "seed"
    return PROMPT_TEMPLATE.format(
        seed_label=seed_label,
        seed_text=seed["text"],
        gold_answer=seed["gold_answer"],
    )


def parse_first_json_array(text: str) -> tuple[list | None, str]:
    """Parse the first JSON array in text using json.JSONDecoder.raw_decode from the first '['."""
    if not text:
        return None, "empty reply"
    idx = text.find("[")
    if idx == -1:
        return None, "no '[' found in reply"
    decoder = json.JSONDecoder()
    try:
        obj, _ = decoder.raw_decode(text, idx)
    except json.JSONDecodeError as exc:
        return None, f"JSONDecodeError at index {idx}: {exc}"
    if not isinstance(obj, list):
        return None, f"decoded JSON is {type(obj).__name__}, expected list"
    return obj, ""


EXPECTED_METHODS = (
    "paraphrase",
    "template",
    "back-translation",
    "evolve-deeper",
    "inspired-new",
    "format-change",
    "code-task",
)


def validate_generation_items(raw_items: list) -> tuple[list[dict], list[dict]]:
    """Validate item shapes in a parsed generation array, returning (valid_items, item_errors)."""
    valid_items: list[dict] = []
    item_errors: list[dict] = []
    for idx, entry in enumerate(raw_items):
        if not isinstance(entry, dict):
            item_errors.append({
                "index": idx,
                "method": "",
                "error": f"expected object, got {type(entry).__name__}",
            })
            continue
        method = entry.get("method")
        item_text = entry.get("item")
        steps = entry.get("solution_steps")
        errs: list[str] = []
        if not isinstance(method, str) or not method.strip():
            errs.append("missing or non-string 'method'")
        if not isinstance(item_text, str) or not item_text.strip():
            errs.append("missing or non-string 'item'")
        if "answer" not in entry:
            errs.append("missing 'answer'")
        if not isinstance(steps, list) or not all(isinstance(s, str) for s in steps):
            errs.append("'solution_steps' must be a list of strings")
        if errs:
            item_errors.append({
                "index": idx,
                "method": method if isinstance(method, str) else "",
                "error": "; ".join(errs),
            })
            continue
        valid_items.append(entry)
    return valid_items, item_errors


def run_generation(seed_path: Path, model_spec: str, out_path: Path) -> dict:
    """Run generation for a seed and model, saving raw reply and parsed items."""
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    prompt = build_prompt(seed)
    resp = models.call(model_spec, prompt)

    items: list[dict] = []
    item_errors: list[dict] = []
    parse_error = ""
    has_code_fences = "```" in (resp["text"] or "")
    if not resp["error"]:
        parsed_list, parse_error = parse_first_json_array(resp["text"])
        if parsed_list is not None:
            items, item_errors = validate_generation_items(parsed_list)
    else:
        parse_error = f"skipped parse due to model error: {resp['error']}"

    result = {
        "seed_id": seed["id"],
        "model": model_spec,
        "model_slug": models.model_slug(model_spec),
        "adapter_settings": models.adapter_metadata(model_spec),
        "prompt": prompt,
        "raw_reply": resp["text"],
        "has_code_fences": has_code_fences,
        "error": resp["error"],
        "stop_reason": resp.get("stop_reason", ""),
        "seconds": resp["seconds"],
        "parse_error": parse_error,
        "item_errors": item_errors,
        "items": items,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=Path, required=True, help="Path to seed JSON file.")
    parser.add_argument("--model", required=True, help="Model spec (e.g. codex:..., gemini:...).")
    parser.add_argument("--out", type=Path, required=True, help="Output JSON path.")
    args = parser.parse_args(argv)

    result = run_generation(args.seed, args.model, args.out)
    status = "OK" if not result["error"] and not result["parse_error"] else "WARN"
    print(
        f"[{status}] seed={result['seed_id']} model={result['model']} "
        f"items={len(result['items'])} seconds={result['seconds']}"
    )
    if result["error"]:
        print(f"  model_error: {result['error']}")
    if result["parse_error"]:
        print(f"  parse_error: {result['parse_error']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
