#!/usr/bin/env python3
"""Download and deterministically select the pinned GSM8K test seed."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import urllib.request
from pathlib import Path

PINNED_REVISION = "3101c7d5072418e28b9008a6636bde82a006892c"
RAW_URL = (
    f"https://raw.githubusercontent.com/openai/grade-school-math/"
    f"{PINNED_REVISION}/grade_school_math/data/test.jsonl"
)
ROW_URL_TEMPLATE = (
    f"https://github.com/openai/grade-school-math/blob/"
    f"{PINNED_REVISION}/grade_school_math/data/test.jsonl#L{{line_no}}"
)
LICENSE_URL = (
    f"https://github.com/openai/grade-school-math/blob/"
    f"{PINNED_REVISION}/LICENSE"
)
EXPECTED_SHA256 = (
    "3730d312f6e3440559ace48831e51066acaca737f6eabec99bccb9e4b3c39d14"
)

A2_MASKS_GSM8K_1011 = [
    {
        "chunk": "Tank capacity",
        "phrase": "capacity of 18000 gallons",
        "span": "18000",
        "original_value": "18000",
        "alternative_value": "12000",
        "alternative_answer": 4000,
    },
    {
        "chunk": "Wanda, day 1",
        "phrase": "filled 1/4 of the tank's capacity",
        "span": "1/4",
        "original_value": "1/4",
        "alternative_value": "1/5",
        "alternative_answer": 8400,
    },
    {
        "chunk": "Ms. B, day 1",
        "phrase": "pumped 3/4 as much water as Wanda",
        "span": "3/4",
        "original_value": "3/4",
        "alternative_value": "1/2",
        "alternative_answer": 7500,
    },
    {
        "chunk": "Wanda, day 2",
        "phrase": "pumped 2/3 of the amount",
        "span": "2/3",
        "original_value": "2/3",
        "alternative_value": "1/3",
        "alternative_answer": 7500,
    },
    {
        "chunk": "Ms. B, day 2",
        "phrase": "pumped 1/3 of the number of gallons",
        "span": "1/3",
        "original_value": "1/3",
        "alternative_value": "2/3",
        "alternative_answer": 4875,
    },
]


def select_row(lines: list[str]) -> tuple[int, dict, int, int]:
    """Select the longest question with >= 8 nonempty solution lines; tie-break by lowest index."""
    best_idx = -1
    best_row: dict | None = None
    best_words = -1
    best_lines = 0

    for idx, raw_line in enumerate(lines):
        if not raw_line.strip():
            continue
        row = json.loads(raw_line)
        answer_text = row["answer"]
        prefix = answer_text.split("####", 1)[0]
        nonempty_lines = sum(1 for ln in prefix.splitlines() if ln.strip())
        if nonempty_lines < 8:
            continue
        word_count = len(row["question"].split())
        if word_count > best_words:
            best_idx = idx
            best_row = row
            best_words = word_count
            best_lines = nonempty_lines

    if best_row is None:
        raise ValueError("No row matched the selection criteria (>= 8 nonempty solution lines).")
    return best_idx, best_row, best_words, best_lines


def parse_gold_answer(answer_text: str) -> int:
    """Extract the integer gold answer after '####'."""
    if "####" not in answer_text:
        raise ValueError("Missing #### marker in GSM8K answer")
    tail = answer_text.split("####", 1)[1].strip().replace(",", "")
    if not re.fullmatch(r"[+-]?[0-9]+", tail):
        raise ValueError(f"Non-integer gold answer: {tail!r}")
    return int(tail)


def parse_solution_steps(answer_text: str) -> list[str]:
    """Return non-empty lines preceding '####'."""
    prefix = answer_text.split("####", 1)[0]
    return [ln.strip() for ln in prefix.splitlines() if ln.strip()]


def fetch_pinned_jsonl(url: str = RAW_URL, expected_sha256: str = EXPECTED_SHA256) -> bytes:
    """Download the pinned GSM8K JSONL and verify its SHA-256."""
    with urllib.request.urlopen(url, timeout=60) as resp:
        data = resp.read()
    digest = hashlib.sha256(data).hexdigest()
    if expected_sha256 and digest != expected_sha256:
        raise ValueError(f"SHA-256 mismatch: got {digest}, expected {expected_sha256}")
    return data


def build_seed_record(idx: int, row: dict) -> dict:
    """Construct the seed JSON object for a selected GSM8K row."""
    gold_answer = parse_gold_answer(row["answer"])
    steps = parse_solution_steps(row["answer"])
    line_no = idx + 1
    record = {
        "id": f"gsm8k-test-{idx}",
        "name": f"GSM8K test row {idx}",
        "text": row["question"],
        "gold_answer": gold_answer,
        "gold_solution_steps": steps,
        "gold_solution_raw": row["answer"],
        "source_url": ROW_URL_TEMPLATE.format(line_no=line_no),
        "dataset_url": RAW_URL,
        "license": "MIT (copyright (c) 2021 OpenAI)",
        "license_url": LICENSE_URL,
        "pinned_revision": PINNED_REVISION,
        "row": idx,
        "sha256": EXPECTED_SHA256,
    }
    if idx == 1011:
        record["a2_masks"] = A2_MASKS_GSM8K_1011
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        type=Path,
        default=None,
        help="Optional output path to write the selected seed JSON (e.g. seeds/gsm8k-test-1011.json).",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Optional local JSONL file to read instead of downloading.",
    )
    args = parser.parse_args(argv)

    if args.input is not None:
        raw_bytes = args.input.read_bytes()
        digest = hashlib.sha256(raw_bytes).hexdigest()
    else:
        raw_bytes = fetch_pinned_jsonl()
        digest = EXPECTED_SHA256

    lines = raw_bytes.decode("utf-8").splitlines()
    idx, row, word_count, line_count = select_row(lines)
    print(
        f"Selected row {idx} (1-based line {idx + 1}), "
        f"words={word_count}, solution_lines={line_count}, sha256={digest}"
    )

    if args.write is not None:
        if digest != EXPECTED_SHA256:
            raise ValueError(
                f"Refusing to write pinned seed provenance: SHA-256 {digest} != expected {EXPECTED_SHA256}"
            )
        record = build_seed_record(idx, row)
        args.write.parent.mkdir(parents=True, exist_ok=True)
        args.write.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
