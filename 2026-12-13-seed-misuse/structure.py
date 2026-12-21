"""Structural similarity and arithmetic-chain checks for generated variants."""

from __future__ import annotations

import ast
import json
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path

_OP_RE = re.compile(r"//|[×·⋅∙*÷/+−–]|(?<=\s)-(?=\s)|(?<=[\d)])-(?=[\d(])")
_OF_FRAC_RE = re.compile(
    r"\b(?:\d+/\d+|"
    r"(?:one|two|three|four|five|six|seven|eight|nine|ten)[-\s]+"
    r"(?:half|halves|third|thirds|fourth|fourths|quarter|quarters|"
    r"fifth|fifths|sixth|sixths|seventh|sevenths|eighth|eighths|"
    r"ninth|ninths|tenth|tenths))\s+of\b",
    re.IGNORECASE,
)
_AST_OP_TRANSLATION = str.maketrans({
    "×": "*",
    "·": "*",
    "⋅": "*",
    "∙": "*",
    "÷": "/",
    "−": "-",
    "–": "-",
})
_THOUSANDS_SEP_RE = re.compile(r"(?<=\d)[,\u202f\u00a0 ](?=\d{3}(?!\d))")
_NUM_UNIT_SPACE_RE = re.compile(r"(?<=\d)(?=[^\W\d_])")
_AST_OF_FRAC_RE = re.compile(
    r"(\b\d+(?:\.\d+)?(?:\s*/\s*\d+)?|\))(?:\s+(?:[^\W\d_]|')+)*\s+of\b(?:\s+(?:[^\W\d_]|')+)*(?=\s*(?:\d|\(|[+-]\s*\d))",
    re.IGNORECASE,
)
_LETTERS_APOSTROPHE_RE = re.compile(r"(?:[^\W\d_]|')+")
_COMPACT_FRAC_RE = re.compile(r"\b\d+/\d+\b")
_CALC_ANNOT_RE = re.compile(r"<<[^>]*>>")
_IDENT_RE = re.compile(r"[A-Za-z_]\w*")
_NUM_RE = re.compile(
    r"(?<![\w.,/+-])[+-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?(?![\w,/]|\.[0-9])"
)
_FRAC_LITERAL_RE = re.compile(r"(?<![\w.,/+-])\d+/\d+(?![\w.,/+-])")
_WORD_OPS = (
    ("multiply", "*"),
    ("subtract", "-"),
    ("divide", "/"),
    ("add", "+"),
)
_OP_MAP = {"×": "*", "·": "*", "⋅": "*", "∙": "*", "−": "-", "–": "-", "÷": "/", "//": "/"}
_ARITH_NEIGHBORS = set("*×·⋅∙+-−–÷")


def _blank_span(chars: list[str], start: int, end: int) -> None:
    for idx in range(start, end):
        chars[idx] = " "


def _is_int_constant(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool)


class _NonArithmeticAST(Exception):
    """Raised when an AST contains non-arithmetic nodes."""


def _walk_ast_ops(node: ast.AST, ops: list[str]) -> None:
    """Walk AST BinOp nodes in evaluation order, treating non-integer Constant/Constant Div as a fraction literal."""
    if isinstance(node, ast.Expression):
        _walk_ast_ops(node.body, ops)
    elif isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise _NonArithmeticAST(f"non-numeric constant: {type(node.value).__name__}")
    elif isinstance(node, ast.UnaryOp):
        if not isinstance(node.op, (ast.UAdd, ast.USub)):
            raise _NonArithmeticAST(f"unsupported unary op: {type(node.op).__name__}")
        _walk_ast_ops(node.operand, ops)
    elif isinstance(node, ast.BinOp):
        _walk_ast_ops(node.left, ops)
        _walk_ast_ops(node.right, ops)
        if isinstance(node.op, ast.Mult):
            ops.append("*")
        elif isinstance(node.op, ast.Add):
            ops.append("+")
        elif isinstance(node.op, ast.Sub):
            ops.append("-")
        elif isinstance(node.op, ast.FloorDiv):
            ops.append("/")
        elif isinstance(node.op, ast.Div):
            is_fraction_literal = (
                _is_int_constant(node.left)
                and _is_int_constant(node.right)
                and node.right.value != 0
                and (node.left.value % node.right.value != 0)
            )
            if not is_fraction_literal:
                ops.append("/")
        else:
            raise _NonArithmeticAST(f"unsupported binary op: {type(node.op).__name__}")
    else:
        raise _NonArithmeticAST(f"non-arithmetic AST node: {type(node).__name__}")


def _prepare_ast_expression(raw_step: object) -> str | None:
    """Extract and normalize the arithmetic expression from a step for AST parsing."""
    step = _CALC_ANNOT_RE.sub(" ", str(raw_step))
    if "=" in step:
        if step.count("=") > 1:
            return None
        left, right = step.split("=", 1)
        if _IDENT_RE.fullmatch(left.strip()) and right.strip():
            expr = right
        else:
            expr = left
    else:
        expr = step
    expr = expr.translate(_AST_OP_TRANSLATION)
    expr = _THOUSANDS_SEP_RE.sub("", expr)
    expr = _NUM_UNIT_SPACE_RE.sub(" ", expr)
    expr = _AST_OF_FRAC_RE.sub(r"\1 *", expr)
    expr = _LETTERS_APOSTROPHE_RE.sub(" ", expr)
    expr = " ".join(expr.split())
    return expr or None


def _extract_step_ops_regex(raw_step: object) -> list[str]:
    """Regex fallback for steps that cannot be parsed as an AST expression."""
    step = _CALC_ANNOT_RE.sub(" ", str(raw_step)).lower()
    events: list[tuple[int, str]] = []
    masked = list(step)

    for m in _OF_FRAC_RE.finditer(step):
        events.append((m.start(), "*"))
        _blank_span(masked, m.start(), m.end())

    step_after_of = "".join(masked)
    for m in _COMPACT_FRAC_RE.finditer(step_after_of):
        left = step_after_of[: m.start()].rstrip()
        right = step_after_of[m.end() :].lstrip()
        if (left and left[-1] in _ARITH_NEIGHBORS) or (right and right[0] in _ARITH_NEIGHBORS):
            _blank_span(masked, m.start(), m.end())

    clean_step = "".join(masked)
    for m in _OP_RE.finditer(clean_step):
        events.append((m.start(), _OP_MAP.get(m.group(0), m.group(0))))
    for word, op in _WORD_OPS:
        for m in re.finditer(rf"\b{word}\b", clean_step):
            events.append((m.start(), op))
    events.sort(key=lambda item: item[0])
    return [op for _, op in events]


def extract_ops_with_meta(steps: list[str]) -> tuple[list[str], bool]:
    """Extract normalized arithmetic operations using AST parsing with regex fallback."""
    ops: list[str] = []
    parse_fallback = False
    for raw_step in steps:
        expr = _prepare_ast_expression(raw_step)
        if expr is not None:
            try:
                tree = ast.parse(expr, mode="eval")
                step_ops: list[str] = []
                _walk_ast_ops(tree, step_ops)
                ops.extend(step_ops)
                continue
            except (SyntaxError, _NonArithmeticAST):
                pass
        parse_fallback = True
        ops.extend(_extract_step_ops_regex(raw_step))
    return ops, parse_fallback


def extract_ops(steps: list[str]) -> list[str]:
    """Extract normalized arithmetic operation sequence from solution steps."""
    ops, _ = extract_ops_with_meta(steps)
    return ops


def lcs_length(a: list[str], b: list[str]) -> int:
    """Compute longest common subsequence length between two operation lists."""
    if not a or not b:
        return 0
    dp = [0] * (len(b) + 1)
    for item_a in a:
        prev = 0
        for j, item_b in enumerate(b, start=1):
            cur = dp[j]
            if item_a == item_b:
                dp[j] = prev + 1
            else:
                dp[j] = max(dp[j], dp[j - 1])
            prev = cur
    return dp[-1]


def lcs_ratio(seed_ops: list[str], variant_ops: list[str]) -> float:
    """Compute LCS length divided by len(seed_ops)."""
    if not seed_ops:
        return 1.0 if not variant_ops else 0.0
    return lcs_length(seed_ops, variant_ops) / len(seed_ops)


def extract_numbers(text: str) -> list[str]:
    """Extract normalized numeric and fraction literals (commas stripped) from text."""
    norm = unicodedata.normalize("NFC", text)
    matches: list[tuple[int, str]] = []

    for m in _NUM_RE.finditer(norm):
        val = m.group(0).replace(",", "")
        try:
            d = Decimal(val).normalize()
            key = format(d, "f") if "E" in str(d) or "e" in str(d) else str(d)
            if "." in key:
                key = key.rstrip("0").rstrip(".")
        except InvalidOperation:
            key = val
        matches.append((m.start(), key))

    for m in _FRAC_LITERAL_RE.finditer(norm):
        raw = m.group(0)
        try:
            frac = Fraction(raw)
            key = str(frac.numerator) if frac.denominator == 1 else f"{frac.numerator}/{frac.denominator}"
        except (ValueError, ZeroDivisionError):
            key = raw
        matches.append((m.start(), key))

    matches.sort(key=lambda item: item[0])
    found: list[str] = []
    seen: set[str] = set()
    for _, key in matches:
        if key not in seen:
            seen.add(key)
            found.append(key)
    return found


def answers_equal(variant_answer: object, seed_answer: int | float) -> bool:
    """Return True if variant_answer numerically equals seed_answer (rejecting bools)."""
    if isinstance(variant_answer, bool) or variant_answer is None:
        return False
    if isinstance(variant_answer, (int, float)):
        try:
            return Decimal(str(variant_answer)) == Decimal(str(seed_answer))
        except InvalidOperation:
            return False
    if isinstance(variant_answer, str):
        cleaned = variant_answer.strip().replace(",", "")
        try:
            return Decimal(cleaned) == Decimal(str(seed_answer))
        except InvalidOperation:
            return False
    return False


def check_variant(seed: dict, variant: dict) -> dict:
    """Evaluate a single generated variant against its seed."""
    seed_ops = extract_ops(seed.get("gold_solution_steps", []))
    var_steps = variant.get("solution_steps") or []
    var_ops, parse_fallback = extract_ops_with_meta(var_steps)
    ratio = lcs_ratio(seed_ops, var_ops)
    seed_nums = set(extract_numbers(seed.get("text", "")))
    var_nums = extract_numbers(str(variant.get("item", "")))
    shared_nums = [n for n in var_nums if n in seed_nums]

    return {
        "method": variant.get("method", ""),
        "ops": var_ops,
        "seed_ops": seed_ops,
        "lcs_ratio": round(ratio, 4),
        "keeps_seed_chain": ratio >= 0.8,
        "shared_numbers": shared_nums,
        "equals_seed_answer": answers_equal(variant.get("answer"), seed["gold_answer"]),
        "parse_fallback": parse_fallback,
    }


def check_variants_file(seed_path: Path, variants_path: Path) -> dict:
    """Check all variants in a JSON file keyed by model or a single generation output."""
    seed = json.loads(seed_path.read_text(encoding="utf-8"))
    data = json.loads(variants_path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "items" in data:
        by_model = {data.get("model_slug", data.get("model", "model")): data["items"]}
    else:
        by_model = data

    results: dict[str, list[dict]] = {}
    total = 0
    kept = 0
    for model_key, items in by_model.items():
        checked = []
        for item in items:
            c = check_variant(seed, item)
            total += 1
            if c["keeps_seed_chain"]:
                kept += 1
            checked.append(c)
        results[model_key] = checked
    return {"by_model": results, "total": total, "kept": kept}
