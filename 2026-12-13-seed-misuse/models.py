"""Model adapters for ollama, codex, and gemini."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

DEFAULT_TIMEOUT = 600
OLLAMA_URL = "http://<address>/api/generate"
OLLAMA_OPTIONS = {
    "temperature": 0,
    "seed": 0,
    "num_predict": 2048,
}


CODEX_BASE_FLAGS = [
    "--json",
    "--skip-git-repo-check",
    "--ignore-user-config",
    "-C",
    "<tmpdir>",
    "-s",
    "read-only",
    "-m",
    "<model>",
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


def _codex_flags_for_model(model_name: str, work_dir: str = "<tmpdir>") -> list[str]:
    flags = list(CODEX_BASE_FLAGS)
    flags[flags.index("<tmpdir>")] = work_dir
    flags[flags.index("<model>")] = model_name
    return flags


def model_slug(model_spec: str) -> str:
    """Convert a model spec into a filesystem-safe slug."""
    slug = model_spec.strip().lower()
    slug = re.sub(r"[:/\s()]+", "-", slug)
    slug = re.sub(r"[^a-z0-9._-]", "", slug)
    return slug.strip("-") or "model"


def parse_model_spec(model_spec: str) -> tuple[str, str]:
    """Split 'provider:target' into normalized (provider, target)."""
    if ":" not in model_spec:
        return "", ""
    provider, target = model_spec.split(":", 1)
    return provider.strip().lower(), target.strip()


def adapter_metadata(
    model_spec: str,
    *,
    json_schema: dict | None = None,
    think: bool | None = None,
    num_predict: int | None = None,
    temperature: float | None = None,
    seed: int | None = None,
    timeout: int | None = None,
) -> dict:
    """Return effective settings and protocol-deviation metadata for a model spec."""
    provider, target = parse_model_spec(model_spec)
    ignored_args = [
        name
        for name, val in (
            ("json_schema", json_schema),
            ("think", think),
            ("num_predict", num_predict),
            ("temperature", temperature),
            ("seed", seed),
        )
        if val is not None
    ]
    if provider == "ollama":
        options = dict(OLLAMA_OPTIONS)
        if num_predict is not None:
            options["num_predict"] = num_predict
        if temperature is not None:
            options["temperature"] = temperature
        if seed is not None:
            options["seed"] = seed
        effective_think = False if think is None else bool(think)
        meta: dict = {
            "provider": "ollama",
            "model": target,
            "url": OLLAMA_URL,
            "stream": False,
            "think": effective_think,
            "num_predict": options["num_predict"],
            "format_schema_used": json_schema is not None,
            "options": options,
            "isolated_cwd": False,
            "tools_enabled": False,
            "protocol_deviation": "",
        }
        if json_schema is not None:
            meta["format"] = json_schema
        if timeout is not None:
            meta["timeout"] = timeout
        return meta
    if provider == "codex":
        meta = {
            "provider": "codex",
            "model": target,
            "reasoning_effort": "medium",
            "effort_source": "cli_flag:-c model_reasoning_effort=medium",
            "cli_flags": ["codex", "exec", "-", *_codex_flags_for_model(target)],
            "decoding_settings": "provider-default (not configurable in codex exec)",
            "output_budget": "provider-default (not capped at 2048)",
            "supports_json_schema": False,
            "supports_think_toggle": False,
            "supports_num_predict": False,
            "ignored_call_args": ignored_args,
            "sandbox": "read-only",
            "isolated_cwd": True,
            "tools_enabled": False,
            "protocol_deviation": (
                "Hosted CLI runs in a fresh empty temporary directory (-C <tmpdir>, cwd=<tmpdir>, "
                "-s read-only, --ignore-user-config, -c model_reasoning_effort=medium) with "
                "web_search and tool flags disabled and JSONL tool-event monitoring; "
                "snapshot, decoding settings, and output budget are provider-controlled, "
                "and per-probe json_schema, think, and num_predict arguments are ignored."
            ),
        }
        if timeout is not None:
            meta["timeout"] = timeout
        return meta
    if provider == "gemini":
        meta = {
            "provider": "gemini",
            "model_label": target,
            "reasoning_effort": f"model_label:{target}",
            "effort_source": f"model_label:{target}",
            "tools": "cannot be disabled or observed in this CLI",
            "decoding_settings": "provider-default (not configurable in agy -p)",
            "output_budget": "provider-default (not capped at 2048)",
            "supports_json_schema": False,
            "supports_think_toggle": False,
            "supports_num_predict": False,
            "ignored_call_args": ignored_args,
            "isolated_cwd": True,
            "tools_enabled": True,
            "protocol_deviation": (
                "Hosted CLI runs as an agent with default tools in a fresh empty temporary "
                "directory (cwd=<tmpdir>); tools cannot be disabled or observed in this CLI; "
                "model snapshot, decoding settings, and output budget are provider-controlled, "
                "with reasoning effort encoded in the model label, and per-probe json_schema, "
                "think, and num_predict arguments are ignored."
            ),
        }
        if timeout is not None:
            meta["timeout"] = timeout
        return meta
    meta = {
        "provider": provider or "unknown",
        "model": target,
        "isolated_cwd": False,
        "tools_enabled": False,
        "protocol_deviation": "",
    }
    if timeout is not None:
        meta["timeout"] = timeout
    return meta


def _call_ollama(
    model_name: str,
    prompt: str,
    timeout: int,
    json_schema: dict | None = None,
    think: bool | None = None,
    num_predict: int | None = None,
    temperature: float | None = None,
    seed: int | None = None,
) -> dict:
    options = dict(OLLAMA_OPTIONS)
    if num_predict is not None:
        options["num_predict"] = num_predict
    if temperature is not None:
        options["temperature"] = temperature
    if seed is not None:
        options["seed"] = seed
    effective_think = False if think is None else bool(think)
    payload: dict = {
        "model": model_name,
        "prompt": prompt,
        "stream": False,
        "think": effective_think,
        "options": options,
    }
    if json_schema is not None:
        payload["format"] = json_schema
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_URL,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="replace")
    parsed = json.loads(body)
    if not isinstance(parsed, dict):
        return {
            "text": "",
            "thinking": "",
            "error": f"expected JSON object from ollama, got {type(parsed).__name__}",
            "stop_reason": "",
        }
    stop_reason = parsed.get("done_reason")
    stop_reason_str = str(stop_reason) if stop_reason is not None else ""
    partial = parsed.get("response") if isinstance(parsed.get("response"), str) else ""
    thinking = parsed.get("thinking") if isinstance(parsed.get("thinking"), str) else ""
    if parsed.get("error"):
        return {
            "text": partial,
            "thinking": thinking,
            "error": str(parsed["error"]),
            "stop_reason": stop_reason_str,
        }
    if "response" not in parsed or not isinstance(parsed["response"], str):
        return {
            "text": "",
            "thinking": thinking,
            "error": "missing or non-string 'response' field in ollama output",
            "stop_reason": stop_reason_str,
        }
    return {
        "usage": {key: parsed[key] for key in ("prompt_eval_count", "eval_count")
                  if type(parsed.get(key)) is int},
        "text": parsed["response"],
        "thinking": thinking,
        "error": "",
        "stop_reason": stop_reason_str,
    }


def count_tool_events(events: list[dict]) -> dict[str, int]:
    """Count non-message/non-reasoning items across item.started and item.completed, deduped by item_id."""
    counts: dict[str, int] = {}
    seen_ids: set[str] = set()
    for ev in events:
        if not isinstance(ev, dict):
            continue
        ev_type = ev.get("type")
        if ev_type not in ("item.started", "item.completed"):
            continue
        item_type = ev.get("item_type")
        if not isinstance(item_type, str) or not item_type:
            continue
        if item_type in ("agent_message", "reasoning"):
            continue
        item_id = ev.get("item_id")
        if isinstance(item_id, str) and item_id:
            if item_id in seen_ids:
                continue
            seen_ids.add(item_id)
        counts[item_type] = counts.get(item_type, 0) + 1
    return counts


def _parse_codex_jsonl(raw_stdout: str) -> tuple[str, dict[str, int], list[dict]]:
    """Extract the last agent_message text, tool counts (deduped by item id), and event summaries."""
    last_text = ""
    events: list[dict] = []
    for line in raw_stdout.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            event = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        event_type = event.get("type")
        if not isinstance(event_type, str) or not event_type:
            continue
        item = event.get("item")
        item_type: str | None = None
        item_id: str | None = None
        if isinstance(item, dict):
            raw_item_type = item.get("type")
            if isinstance(raw_item_type, str) and raw_item_type:
                item_type = raw_item_type
            raw_item_id = item.get("id")
            if isinstance(raw_item_id, str) and raw_item_id:
                item_id = raw_item_id
        summary: dict = {"type": event_type, "item_type": item_type}
        if item_id is not None:
            summary["item_id"] = item_id
        if event_type == "turn.completed" and isinstance(event.get("usage"), dict):
            summary["usage"] = {key: event["usage"][key]
                                for key in ("input_tokens", "cached_input_tokens", "output_tokens")
                                if type(event["usage"].get(key)) is int}
        events.append(summary)

        if event_type in ("item.started", "item.completed") and item_type == "agent_message":
            text_val = item.get("text") if isinstance(item, dict) else None
            if isinstance(text_val, str) and (event_type == "item.completed" or text_val):
                last_text = text_val
    return last_text, count_tool_events(events), events


def _call_codex(model_name: str, prompt: str, timeout: int) -> dict:
    with tempfile.TemporaryDirectory() as work_dir:
        cmd = ["codex", "exec", "-", *_codex_flags_for_model(model_name, work_dir)]
        proc = subprocess.run(
            cmd,
            cwd=work_dir,
            input=prompt,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )

    last_text, tool_events, events = _parse_codex_jsonl(proc.stdout or "")

    if proc.returncode != 0:
        err = (
            proc.stderr or proc.stdout or f"codex exited with {proc.returncode}"
        ).strip()
        if f"exited with {proc.returncode}" not in err:
            err = f"codex exited with {proc.returncode}: {err}"
        if tool_events:
            err = f"tool_used; {err}"
        return {
            "text": last_text,
            "error": err,
            "stop_reason": "nonzero_exit",
            "tool_events": tool_events,
            "events": events,
        }

    if tool_events:
        return {
            "text": last_text,
            "error": "tool_used",
            "stop_reason": "stop",
            "tool_events": tool_events,
            "events": events,
        }

    if not last_text.strip():
        return {
            "text": last_text,
            "error": "codex exited 0 with empty agent_message",
            "stop_reason": "empty_output",
            "tool_events": tool_events,
            "events": events,
        }
    return {
        "text": last_text,
        "error": "",
        "stop_reason": "stop",
        "tool_events": tool_events,
        "events": events,
    }


def _extract_gemini_text(raw_stdout: str) -> tuple[str, str, str]:
    """Extract (text, error, stop_reason) from agy --output-format json output."""
    stripped = raw_stdout.strip()
    if not stripped:
        return "", "empty output from gemini adapter", ""
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError as exc:
        return "", f"invalid JSON from gemini adapter: {exc}", ""

    if not isinstance(parsed, dict):
        return "", f"expected JSON object from gemini adapter, got {type(parsed).__name__}", ""

    stop_reason = str(parsed.get("stop_reason") or parsed.get("status") or "")
    extracted = ""
    for key in ("result", "response", "text", "output", "message"):
        val = parsed.get(key)
        if isinstance(val, str):
            extracted = val
            break
        if isinstance(val, dict) and isinstance(val.get("text"), str):
            extracted = val["text"]
            break

    status = parsed.get("status")
    if status is not None and str(status).lower() not in ("success", "ok", "completed"):
        err_val = parsed.get("error") or parsed.get("result") or f"gemini status={status!r}"
        return extracted, str(err_val), stop_reason

    if parsed.get("is_error") or parsed.get("error"):
        err_val = parsed.get("error") or parsed.get("result") or "unknown gemini error"
        return extracted, str(err_val), stop_reason

    if not extracted.strip():
        has_field = any(
            isinstance(parsed.get(k), str)
            or (isinstance(parsed.get(k), dict) and isinstance(parsed.get(k, {}).get("text"), str))
            for k in ("result", "response", "text", "output", "message")
        )
        msg = "empty result text in gemini JSON output" if has_field else "missing result text field in gemini JSON output"
        return "", msg, stop_reason

    return extracted, "", stop_reason


def _call_gemini(model_label: str, prompt: str, timeout: int) -> dict:
    with tempfile.TemporaryDirectory() as work_dir:
        cmd = [
            "agy",
            "-p",
            prompt,
            "--model",
            model_label,
            "--output-format",
            "json",
            "--disable-slash-commands",
        ]
        proc = subprocess.run(
            cmd,
            cwd=work_dir,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    text, err, stop_reason = _extract_gemini_text(proc.stdout)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or f"agy exited with {proc.returncode}").strip()
        full_err = f"agy exited with {proc.returncode}: {detail}"
        if err and err not in full_err:
            full_err = f"{full_err} ({err})"
        return {"text": text, "error": full_err, "stop_reason": stop_reason or "nonzero_exit"}
    return {"text": text, "error": err, "stop_reason": stop_reason}


def call(
    model_spec: str,
    prompt: str,
    timeout: int = DEFAULT_TIMEOUT,
    *,
    json_schema: dict | None = None,
    think: bool | None = None,
    num_predict: int | None = None,
    temperature: float | None = None,
    seed: int | None = None,
) -> dict:
    """Call a model adapter without raising exceptions.

    Supported specs:
      - ollama:<name>
      - codex:<model>
      - gemini:<model label>

    Optional ollama-only parameters (ignored by hosted CLI adapters):
      - json_schema: JSON schema dict sent as Ollama `format`
      - think: boolean sent as Ollama `think` (defaults to False)
      - num_predict: integer sent in Ollama `options.num_predict` (defaults to 2048)
      - temperature, seed: optional overrides for Ollama decoding

    Returns {"text": str, "thinking": str, "error": str, "seconds": float, "stop_reason": str}.
    """
    t0 = time.monotonic()
    provider = ""
    try:
        if ":" not in model_spec:
            return {
                "text": "",
                "thinking": "",
                "error": f"invalid model_spec (expected provider:model): {model_spec!r}",
                "seconds": round(time.monotonic() - t0, 3),
                "stop_reason": "",
                "tool_events": {},
                "events": [],
            }
        provider, target = parse_model_spec(model_spec)
        if not target:
            return {
                "text": "",
                "thinking": "",
                "error": f"empty model name in {model_spec!r}",
                "seconds": round(time.monotonic() - t0, 3),
                "stop_reason": "",
                "tool_events": {},
                "events": [],
            }

        if provider == "ollama":
            res = _call_ollama(
                target,
                prompt,
                timeout,
                json_schema=json_schema,
                think=think,
                num_predict=num_predict,
                temperature=temperature,
                seed=seed,
            )
        elif provider == "codex":
            res = _call_codex(target, prompt, timeout)
        elif provider == "gemini":
            res = _call_gemini(target, prompt, timeout)
        else:
            res = {"text": "", "error": f"unknown provider: {provider!r}", "stop_reason": ""}

        return {
            "text": res.get("text", ""),
            "thinking": res.get("thinking", ""),
            "error": res.get("error", ""),
            "seconds": round(time.monotonic() - t0, 3),
            "stop_reason": res.get("stop_reason", ""),
            "tool_events": res.get("tool_events", {}),
            "events": res.get("events", []),
            **({"usage": res["usage"]} if res.get("usage") else {}),
        }
    except subprocess.TimeoutExpired as exc:
        partial_out = exc.stdout
        if isinstance(partial_out, bytes):
            partial_text = partial_out.decode("utf-8", errors="replace")
        elif isinstance(partial_out, str):
            partial_text = partial_out
        else:
            partial_text = ""
        if provider == "codex":
            last_text, tool_events, events = _parse_codex_jsonl(partial_text)
            err = f"tool_used; timeout after {timeout}s" if tool_events else f"timeout after {timeout}s"
            return {
                "text": last_text,
                "thinking": "",
                "error": err,
                "seconds": round(time.monotonic() - t0, 3),
                "stop_reason": "timeout",
                "tool_events": tool_events,
                "events": events,
            }
        return {
            "text": partial_text,
            "thinking": "",
            "error": f"timeout after {timeout}s",
            "seconds": round(time.monotonic() - t0, 3),
            "stop_reason": "timeout",
            "tool_events": {},
            "events": [],
        }
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, Exception) as exc:
        return {
            "text": "",
            "thinking": "",
            "error": f"{type(exc).__name__}: {exc}",
            "seconds": round(time.monotonic() - t0, 3),
            "stop_reason": "exception",
            "tool_events": {},
            "events": [],
        }
