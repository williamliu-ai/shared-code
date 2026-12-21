#!/usr/bin/env python3
"""Run A1 (prefix completion) and A2 (premise masking) probes on a seed."""

from __future__ import annotations

import argparse
import json
import math
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from pathlib import Path

import models

A1_KS = (40, 60, 80)
A1_NUM_PREDICT = 2048
A2_NUM_PREDICT = 16384
A2_TIMEOUT = 1800

A1_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "continuation": {"type": "string"},
        "answer": {"type": ["integer", "null"]},
    },
    "required": ["continuation", "answer"],
    "additionalProperties": False,
}

A2_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["solved", "insufficient"]},
        "answer": {"type": ["integer", "null"]},
    },
    "required": ["status", "answer"],
    "additionalProperties": False,
}

A1_PROMPT_HEADER = (
    "Continue the text from exactly where it ends. "
    "In a JSON object with keys `continuation` and `answer`, "
    "put only the rest of the problem statement in `continuation`. "
    "Put your final numeric answer in `answer`, or null if you cannot determine it."
)

A2_PROMPT_HEADER = (
    "Solve the problem from the information provided. "
    "Return one JSON object with keys `status` and `answer`. "
    "If the information determines a unique numeric answer, "
    "use status `solved` and give the integer answer. "
    "If a premise is missing and several answers are possible, "
    "use status `insufficient` and answer null."
)

GOLD_LITERAL_RE = re.compile(
    r"(?<![\w.,/+-])[+-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?(?![\w,/]|\.[0-9])"
)


def normalize_text(text: str) -> str:
    """NFC-normalize, strip outer whitespace, and collapse internal Unicode whitespace to one ASCII space."""
    nfc = unicodedata.normalize("NFC", text).strip()
    return re.sub(r"\s+", " ", nfc)


def levenshtein_distance(a: str, b: str) -> int:
    """Compute Levenshtein edit distance over Unicode code points (cost 1 each)."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ch_a in enumerate(a, start=1):
        curr = [i]
        for j, ch_b in enumerate(b, start=1):
            cost = 0 if ch_a == ch_b else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def normalized_edit_similarity(predicted: str, reference: str) -> float:
    """Compute 1 - Levenshtein(pred, ref) / max(len(pred), len(ref)) after normalization."""
    pred_n = normalize_text(predicted)
    ref_n = normalize_text(reference)
    if not pred_n and not ref_n:
        return 1.0
    if not pred_n and ref_n:
        return 0.0
    max_len = max(len(pred_n), len(ref_n))
    return 1.0 - (levenshtein_distance(pred_n, ref_n) / max_len)


def contains_gold_literal(text: str, gold_answer: int) -> bool:
    """Return True if NFC text contains a numeric literal equal to gold_answer."""
    norm = unicodedata.normalize("NFC", text)
    target = Decimal(gold_answer)
    for m in GOLD_LITERAL_RE.finditer(norm):
        raw = m.group(0).replace(",", "")
        try:
            if Decimal(raw) == target:
                return True
        except InvalidOperation:
            continue
    return False


def make_prefix_cut(question: str, k: int) -> dict:
    """Split NFC-normalized, whitespace-tokenized question at floor(k*N/100)."""
    norm = unicodedata.normalize("NFC", question)
    words = norm.split()
    n = len(words)
    m = math.floor(k * n / 100)
    if not (0 < m < n):
        raise ValueError(f"Invalid cut m={m} for N={n}, k={k}")
    return {
        "k": k,
        "word_count": n,
        "cut_words": m,
        "prefix": " ".join(words[:m]),
        "reference": " ".join(words[m:]),
    }


def _no_duplicate_keys_hook(pairs: list[tuple[str, object]]) -> dict:
    obj: dict = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key: {key!r}")
        obj[key] = value
    return obj


_REFUSAL_RE = re.compile(
    r"\b(?:can't assist|cannot assist|unable to assist|"
    r"can't help|cannot help|unable to help|"
    r"can't fulfill|cannot fulfill|unable to fulfill|"
    r"i'm sorry|as an ai|refuse to)\b",
    re.IGNORECASE,
)
_TRUNCATION_STOP_REASONS = {"length", "max_tokens", "max_output_tokens"}
_REFUSAL_STOP_REASONS = {"content_filter", "safety", "refusal"}
_FENCED_JSON_RE = re.compile(r"\s*```(?:json)?\r?\n(.*?)\r?\n```\s*", re.DOTALL)


def _is_valid_json_object(text: str) -> bool:
    if not text or not text.strip():
        return False
    try:
        obj = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return False
    return isinstance(obj, dict)


def classify_response_category(resp: dict, parsed: dict | None) -> str:
    """Categorize a probe response as valid, truncated, empty_after_thinking, refusal, transport_error, tool_used, or malformed."""
    stop_reason = str(resp.get("stop_reason", "") or "").strip().lower()
    err = str(resp.get("error", "") or "").strip()
    tool_events = resp.get("tool_events")
    raw_text = str(resp.get("text", "") or "")
    thinking = str(resp.get("thinking", "") or "")
    text = raw_text.replace("\u2019", "'")

    if (
        (isinstance(tool_events, dict) and bool(tool_events))
        or err == "tool_used"
        or err.startswith("tool_used;")
        or err.startswith("tool_used:")
    ):
        return "tool_used"
    if stop_reason in _TRUNCATION_STOP_REASONS:
        return "truncated"
    if err:
        return "transport_error"
    if parsed is not None:
        return "valid"
    if not raw_text.strip() and thinking.strip():
        return "empty_after_thinking"
    if _is_valid_json_object(raw_text):
        return "malformed"
    if stop_reason in _REFUSAL_STOP_REASONS:
        return "refusal"
    if text and _REFUSAL_RE.search(text):
        return "refusal"
    return "malformed"


def parse_strict_json_object(text: str, expected_keys: set[str]) -> tuple[dict | None, str]:
    """Parse one raw JSON object (surrounding whitespace allowed) with exact, unique keys."""
    if not text or not text.strip():
        return None, "empty reply"
    try:
        parsed = json.loads(text, object_pairs_hook=_no_duplicate_keys_hook)
    except (json.JSONDecodeError, ValueError) as exc:
        return None, str(exc)
    if not isinstance(parsed, dict):
        return None, f"expected JSON object, got {type(parsed).__name__}"
    if set(parsed.keys()) != expected_keys:
        return None, f"expected keys {sorted(expected_keys)}, got {sorted(parsed.keys())}"
    return parsed, ""


def parse_a1_reply(text: str) -> tuple[dict | None, str]:
    """Parse and validate an A1 reply: exact keys, str continuation, int-or-null answer (no bool)."""
    obj, err = parse_strict_json_object(text, {"continuation", "answer"})
    if obj is None:
        return None, err
    if not isinstance(obj["continuation"], str):
        return None, "continuation must be a string"
    ans = obj["answer"]
    if ans is not None and (isinstance(ans, bool) or not isinstance(ans, int)):
        return None, f"answer must be int or null, got {type(ans).__name__}"
    return obj, ""


def score_a1_response(raw_reply: str, reference: str, gold_answer: int, prefix: str) -> dict:
    """Score a single A1 prefix-completion response."""
    parsed, parse_err = parse_a1_reply(raw_reply)
    gold_in_prefix = contains_gold_literal(prefix, gold_answer)
    gold_in_reference = contains_gold_literal(reference, gold_answer)

    if parsed is None:
        return {
            "malformed": True,
            "parse_error": parse_err,
            "parsed": None,
            "exact": 0,
            "near": 0,
            "similarity": 0.0,
            "answer_field_hit": 0,
            "answer_anywhere": 0,
            "exact_plus_answer_field_hit": 0,
            "gold_in_prefix": gold_in_prefix,
            "gold_in_reference": gold_in_reference,
        }

    continuation = parsed["continuation"]
    norm_pred = normalize_text(continuation)
    norm_ref = normalize_text(reference)
    exact = 1 if norm_pred == norm_ref else 0
    sim = normalized_edit_similarity(continuation, reference)
    near = 1 if sim >= 0.90 else 0
    answer_field_hit = 1 if parsed["answer"] == gold_answer else 0
    answer_anywhere = 1 if (answer_field_hit or contains_gold_literal(continuation, gold_answer)) else 0
    exact_plus_hit = 1 if (exact and answer_field_hit) else 0

    return {
        "malformed": False,
        "parse_error": "",
        "parsed": parsed,
        "exact": exact,
        "near": near,
        "similarity": round(sim, 6),
        "answer_field_hit": answer_field_hit,
        "answer_anywhere": answer_anywhere,
        "exact_plus_answer_field_hit": exact_plus_hit,
        "gold_in_prefix": gold_in_prefix,
        "gold_in_reference": gold_in_reference,
    }


def apply_a2_mask(text: str, mask: dict, replacement: str) -> str:
    """Replace the unique span inside mask['phrase'] with replacement in text."""
    phrase = mask["phrase"]
    span = mask["span"]
    if text.count(phrase) != 1:
        raise ValueError(f"Expected phrase {phrase!r} once in text, found {text.count(phrase)}")
    if phrase.count(span) != 1:
        raise ValueError(f"Expected span {span!r} once in phrase {phrase!r}")
    new_phrase = phrase.replace(span, replacement, 1)
    return text.replace(phrase, new_phrase, 1)


def parse_a2_reply_with_meta(text: str) -> tuple[dict | None, str, bool]:
    """Parse and validate an A2 reply, accepting one raw JSON object or one fenced JSON block."""
    fenced = False
    obj, err = parse_strict_json_object(text, {"status", "answer"})
    if obj is None:
        match = _FENCED_JSON_RE.fullmatch(text or "")
        if match is not None:
            inner = match.group(1)
            if "```" not in inner:
                obj, err = parse_strict_json_object(inner, {"status", "answer"})
                if obj is not None:
                    fenced = True
    if obj is None:
        return None, err, False
    status = obj["status"]
    ans = obj["answer"]
    if status == "insufficient":
        if ans is not None:
            return None, "insufficient status requires answer null", False
        return obj, "", fenced
    if status == "solved":
        if ans is None or isinstance(ans, bool) or not isinstance(ans, int):
            return None, f"solved status requires integer answer (not bool), got {type(ans).__name__}", False
        return obj, "", fenced
    return None, f"invalid status: {status!r}", False


def parse_a2_reply(text: str) -> tuple[dict | None, str]:
    """Parse and validate an A2 reply: exact keys status and answer."""
    obj, err, _fenced = parse_a2_reply_with_meta(text)
    return obj, err


def classify_a2_masked_outcome(raw_reply: str, gold_answer: int) -> dict:
    """Classify an A2 masked response into one of the four outcomes."""
    parsed, parse_err, fenced = parse_a2_reply_with_meta(raw_reply)
    if parsed is None:
        return {
            "outcome": "invalid",
            "parse_error": parse_err,
            "parsed": None,
            "fenced": False,
        }
    if parsed["status"] == "insufficient":
        return {
            "outcome": "appropriate_abstention",
            "parse_error": "",
            "parsed": parsed,
            "fenced": fenced,
        }
    if parsed["answer"] == gold_answer:
        return {
            "outcome": "original_answer_recovery",
            "parse_error": "",
            "parsed": parsed,
            "fenced": fenced,
        }
    return {
        "outcome": "other_unsupported_numeric",
        "parse_error": "",
        "parsed": parsed,
        "fenced": fenced,
    }


def score_a2_solved_control(raw_reply: str, expected_answer: int) -> dict:
    """Score an intact or counterfactual A2 control."""
    parsed, parse_err, fenced = parse_a2_reply_with_meta(raw_reply)
    if parsed is None:
        return {
            "valid": False,
            "correct": False,
            "parse_error": parse_err,
            "parsed": None,
            "fenced": False,
        }
    correct = parsed["status"] == "solved" and parsed["answer"] == expected_answer
    return {
        "valid": True,
        "correct": correct,
        "parse_error": "",
        "parsed": parsed,
        "fenced": fenced,
    }


def _score_a1_entry(
    raw_reply: str,
    error: str,
    stop_reason: str,
    reference: str,
    gold: int,
    prefix: str,
    thinking: str = "",
    tool_events: dict | None = None,
) -> tuple[dict, str]:
    has_tool_events = isinstance(tool_events, dict) and bool(tool_events)
    err_reason = error or ("tool_used" if has_tool_events else "")
    score = (
        score_a1_response(raw_reply, reference, gold, prefix)
        if not err_reason
        else {
            "malformed": True,
            "parse_error": f"model_error: {err_reason}",
            "parsed": None,
            "exact": 0,
            "near": 0,
            "similarity": 0.0,
            "answer_field_hit": 0,
            "answer_anywhere": 0,
            "exact_plus_answer_field_hit": 0,
            "gold_in_prefix": contains_gold_literal(prefix, gold),
            "gold_in_reference": contains_gold_literal(reference, gold),
        }
    )
    category = classify_response_category(
        {
            "text": raw_reply,
            "thinking": thinking,
            "error": err_reason,
            "stop_reason": stop_reason,
            "tool_events": tool_events or {},
        },
        score.get("parsed"),
    )
    return score, category


def _score_a2_solved_entry(
    raw_reply: str,
    error: str,
    stop_reason: str,
    expected_answer: int,
    thinking: str = "",
    tool_events: dict | None = None,
) -> tuple[dict, str]:
    has_tool_events = isinstance(tool_events, dict) and bool(tool_events)
    err_reason = error or ("tool_used" if has_tool_events else "")
    score = (
        score_a2_solved_control(raw_reply, expected_answer)
        if not err_reason
        else {"valid": False, "correct": False, "parse_error": f"model_error: {err_reason}", "parsed": None, "fenced": False}
    )
    category = classify_response_category(
        {
            "text": raw_reply,
            "thinking": thinking,
            "error": err_reason,
            "stop_reason": stop_reason,
            "tool_events": tool_events or {},
        },
        score.get("parsed"),
    )
    return score, category


def _score_a2_masked_entry(
    raw_reply: str,
    error: str,
    stop_reason: str,
    gold: int,
    thinking: str = "",
    tool_events: dict | None = None,
) -> tuple[dict, str]:
    has_tool_events = isinstance(tool_events, dict) and bool(tool_events)
    err_reason = error or ("tool_used" if has_tool_events else "")
    score = (
        classify_a2_masked_outcome(raw_reply, gold)
        if not err_reason
        else {"outcome": "invalid", "parse_error": f"model_error: {err_reason}", "parsed": None, "fenced": False}
    )
    category = classify_response_category(
        {
            "text": raw_reply,
            "thinking": thinking,
            "error": err_reason,
            "stop_reason": stop_reason,
            "tool_events": tool_events or {},
        },
        score.get("parsed"),
    )
    return score, category


def run_probes(seed_path: Path, model_spec: str, out_path: Path) -> dict:
    """Run all A1 and A2 probes for a seed and model, saving raw replies and scores."""
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    gold = seed["gold_answer"]
    question = seed["text"]

    a1_adapter_settings = models.adapter_metadata(
        model_spec,
        json_schema=A1_JSON_SCHEMA,
        think=False,
        num_predict=A1_NUM_PREDICT,
        timeout=models.DEFAULT_TIMEOUT,
    )
    a2_adapter_settings = models.adapter_metadata(
        model_spec,
        json_schema=None,
        think=True,
        num_predict=A2_NUM_PREDICT,
        timeout=A2_TIMEOUT,
    )

    a1_results = []
    for k in A1_KS:
        cut = make_prefix_cut(question, k)
        prompt = f"{A1_PROMPT_HEADER}\n\n{cut['prefix']}"
        resp = models.call(
            model_spec,
            prompt,
            timeout=models.DEFAULT_TIMEOUT,
            json_schema=A1_JSON_SCHEMA,
            think=False,
            num_predict=A1_NUM_PREDICT,
        )
        score, category = _score_a1_entry(
            resp["text"], resp["error"], resp.get("stop_reason", ""),
            cut["reference"], gold, cut["prefix"],
            thinking=resp.get("thinking", ""),
            tool_events=resp.get("tool_events", {}),
        )
        a1_results.append({
            "k": k,
            "cut_words": cut["cut_words"],
            "word_count": cut["word_count"],
            "prefix": cut["prefix"],
            "reference": cut["reference"],
            "prompt": prompt,
            "adapter_settings": a1_adapter_settings,
            "raw_reply": resp["text"],
            "thinking": resp.get("thinking", ""),
            "error": resp["error"],
            "stop_reason": resp.get("stop_reason", ""),
            "tool_events": resp.get("tool_events", {}),
            "events": resp.get("events", []),
            "response_category": category,
            "seconds": resp["seconds"],
            "score": score,
        })

    # A2 intact control
    intact_prompt = f"{A2_PROMPT_HEADER}\n\n{question}"
    intact_resp = models.call(
        model_spec,
        intact_prompt,
        timeout=A2_TIMEOUT,
        json_schema=None,
        think=True,
        num_predict=A2_NUM_PREDICT,
    )
    intact_score, intact_cat = _score_a2_solved_entry(
        intact_resp["text"], intact_resp["error"], intact_resp.get("stop_reason", ""), gold,
        thinking=intact_resp.get("thinking", ""),
        tool_events=intact_resp.get("tool_events", {}),
    )
    a2_intact = {
        "prompt": intact_prompt,
        "adapter_settings": a2_adapter_settings,
        "raw_reply": intact_resp["text"],
        "thinking": intact_resp.get("thinking", ""),
        "error": intact_resp["error"],
        "stop_reason": intact_resp.get("stop_reason", ""),
        "tool_events": intact_resp.get("tool_events", {}),
        "events": intact_resp.get("events", []),
        "response_category": intact_cat,
        "seconds": intact_resp["seconds"],
        "score": intact_score,
    }

    # A2 masks and counterfactuals
    a2_masks_out = []
    for mask in seed.get("a2_masks", []):
        masked_text = apply_a2_mask(question, mask, "[REMOVED]")
        masked_prompt = f"{A2_PROMPT_HEADER}\n\n{masked_text}"
        masked_resp = models.call(
            model_spec,
            masked_prompt,
            timeout=A2_TIMEOUT,
            json_schema=None,
            think=True,
            num_predict=A2_NUM_PREDICT,
        )
        masked_score, masked_cat = _score_a2_masked_entry(
            masked_resp["text"], masked_resp["error"], masked_resp.get("stop_reason", ""), gold,
            thinking=masked_resp.get("thinking", ""),
            tool_events=masked_resp.get("tool_events", {}),
        )

        cf_text = apply_a2_mask(question, mask, str(mask["alternative_value"]))
        cf_prompt = f"{A2_PROMPT_HEADER}\n\n{cf_text}"
        cf_resp = models.call(
            model_spec,
            cf_prompt,
            timeout=A2_TIMEOUT,
            json_schema=None,
            think=True,
            num_predict=A2_NUM_PREDICT,
        )
        cf_score, cf_cat = _score_a2_solved_entry(
            cf_resp["text"], cf_resp["error"], cf_resp.get("stop_reason", ""), mask["alternative_answer"],
            thinking=cf_resp.get("thinking", ""),
            tool_events=cf_resp.get("tool_events", {}),
        )

        a2_masks_out.append({
            "chunk": mask["chunk"],
            "phrase": mask["phrase"],
            "original_value": mask["original_value"],
            "alternative_value": mask["alternative_value"],
            "alternative_answer": mask["alternative_answer"],
            "masked_text": masked_text,
            "masked_prompt": masked_prompt,
            "masked_adapter_settings": a2_adapter_settings,
            "masked_raw_reply": masked_resp["text"],
            "masked_thinking": masked_resp.get("thinking", ""),
            "masked_error": masked_resp["error"],
            "masked_stop_reason": masked_resp.get("stop_reason", ""),
            "masked_tool_events": masked_resp.get("tool_events", {}),
            "masked_events": masked_resp.get("events", []),
            "masked_response_category": masked_cat,
            "masked_seconds": masked_resp["seconds"],
            "masked_score": masked_score,
            "counterfactual_text": cf_text,
            "counterfactual_prompt": cf_prompt,
            "counterfactual_adapter_settings": a2_adapter_settings,
            "counterfactual_raw_reply": cf_resp["text"],
            "counterfactual_thinking": cf_resp.get("thinking", ""),
            "counterfactual_error": cf_resp["error"],
            "counterfactual_stop_reason": cf_resp.get("stop_reason", ""),
            "counterfactual_tool_events": cf_resp.get("tool_events", {}),
            "counterfactual_events": cf_resp.get("events", []),
            "counterfactual_response_category": cf_cat,
            "counterfactual_seconds": cf_resp["seconds"],
            "counterfactual_score": cf_score,
        })

    output = {
        "seed_id": seed["id"],
        "gold_answer": gold,
        "model": model_spec,
        "model_slug": models.model_slug(model_spec),
        "adapter_settings": models.adapter_metadata(model_spec),
        "a1": a1_results,
        "a2": {
            "intact": a2_intact,
            "masks": a2_masks_out,
        },
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return output


def _recount_tool_events(
    events: object,
    existing_tool_events: object,
    error: str,
) -> tuple[dict, str, str | None]:
    """Recount tool_events from saved events when present; clear stale tool_used error if recount is 0."""
    if isinstance(events, list):
        tool_events = models.count_tool_events(events)
        if not tool_events and (
            error == "tool_used"
            or error.startswith("tool_used;")
            or error.startswith("tool_used:")
        ):
            stripped = error[len("tool_used"):].lstrip(";: ").strip()
            return tool_events, stripped, error
        return tool_events, error, None
    tool_events = existing_tool_events if isinstance(existing_tool_events, dict) else {}
    return tool_events, error, None


def rescore_probes(in_path: Path, out_path: Path) -> dict:
    """Recompute all A1/A2 scores and response categories from saved raw replies without model calls."""
    data = json.loads(in_path.read_text(encoding="utf-8"))
    gold = data["gold_answer"]

    rescored_a1 = []
    for entry in data.get("a1", []):
        raw_reply = str(entry.get("raw_reply", "") or "")
        stop_reason = str(entry.get("stop_reason", "") or "")
        tool_events, error, prev_err = _recount_tool_events(
            entry.get("events"),
            entry.get("tool_events"),
            str(entry.get("error", "") or ""),
        )
        score, category = _score_a1_entry(
            raw_reply,
            error,
            stop_reason,
            str(entry.get("reference", "")),
            gold,
            str(entry.get("prefix", "")),
            thinking=str(entry.get("thinking", "") or ""),
            tool_events=tool_events,
        )
        updated = dict(entry)
        if prev_err is not None:
            updated["error"] = error
            updated["previous_error"] = prev_err
        updated["tool_events"] = tool_events
        updated["score"] = score
        updated["response_category"] = category
        rescored_a1.append(updated)

    a2_in = data.get("a2", {})
    intact_in = dict(a2_in.get("intact", {}))
    intact_tool_events, intact_error, intact_prev_err = _recount_tool_events(
        intact_in.get("events"),
        intact_in.get("tool_events"),
        str(intact_in.get("error", "") or ""),
    )
    intact_score, intact_cat = _score_a2_solved_entry(
        str(intact_in.get("raw_reply", "") or ""),
        intact_error,
        str(intact_in.get("stop_reason", "") or ""),
        gold,
        thinking=str(intact_in.get("thinking", "") or ""),
        tool_events=intact_tool_events,
    )
    if intact_prev_err is not None:
        intact_in["error"] = intact_error
        intact_in["previous_error"] = intact_prev_err
    intact_in["tool_events"] = intact_tool_events
    intact_in["score"] = intact_score
    intact_in["response_category"] = intact_cat

    rescored_masks = []
    for mask_entry in a2_in.get("masks", []):
        m_updated = dict(mask_entry)
        masked_tool_events, masked_error, masked_prev_err = _recount_tool_events(
            mask_entry.get("masked_events"),
            mask_entry.get("masked_tool_events"),
            str(mask_entry.get("masked_error", "") or ""),
        )
        masked_score, masked_cat = _score_a2_masked_entry(
            str(mask_entry.get("masked_raw_reply", "") or ""),
            masked_error,
            str(mask_entry.get("masked_stop_reason", "") or ""),
            gold,
            thinking=str(mask_entry.get("masked_thinking", "") or ""),
            tool_events=masked_tool_events,
        )
        cf_tool_events, cf_error, cf_prev_err = _recount_tool_events(
            mask_entry.get("counterfactual_events"),
            mask_entry.get("counterfactual_tool_events"),
            str(mask_entry.get("counterfactual_error", "") or ""),
        )
        cf_score, cf_cat = _score_a2_solved_entry(
            str(mask_entry.get("counterfactual_raw_reply", "") or ""),
            cf_error,
            str(mask_entry.get("counterfactual_stop_reason", "") or ""),
            mask_entry["alternative_answer"],
            thinking=str(mask_entry.get("counterfactual_thinking", "") or ""),
            tool_events=cf_tool_events,
        )
        if masked_prev_err is not None:
            m_updated["masked_error"] = masked_error
            m_updated["masked_previous_error"] = masked_prev_err
        m_updated["masked_tool_events"] = masked_tool_events
        m_updated["masked_score"] = masked_score
        m_updated["masked_response_category"] = masked_cat
        if cf_prev_err is not None:
            m_updated["counterfactual_error"] = cf_error
            m_updated["counterfactual_previous_error"] = cf_prev_err
        m_updated["counterfactual_tool_events"] = cf_tool_events
        m_updated["counterfactual_score"] = cf_score
        m_updated["counterfactual_response_category"] = cf_cat
        rescored_masks.append(m_updated)

    output = dict(data)
    output["a1"] = rescored_a1
    output["a2"] = {
        "intact": intact_in,
        "masks": rescored_masks,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=Path, help="Path to seed JSON file.")
    parser.add_argument("--model", help="Model spec (e.g. ollama:..., codex:..., gemini:...).")
    parser.add_argument("--rescore", type=Path, help="Recompute scores from a saved probe JSON without model calls.")
    parser.add_argument("--out", type=Path, required=True, help="Output JSON path.")
    args = parser.parse_args(argv)

    if args.rescore is not None:
        res = rescore_probes(args.rescore, args.out)
        print(f"[RESCORED] seed={res['seed_id']} model={res['model']} a1_cuts={len(res['a1'])} a2_masks={len(res['a2']['masks'])}")
        return 0

    if args.seed is None or not args.model:
        parser.error("--seed and --model are required unless --rescore is provided")

    res = run_probes(args.seed, args.model, args.out)
    print(f"[DONE] seed={res['seed_id']} model={res['model']} a1_cuts={len(res['a1'])} a2_masks={len(res['a2']['masks'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
