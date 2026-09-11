"""Claude Code transcript reader (~/.claude/projects/<slug>/<session>.jsonl, plus <session>/subagents/*.jsonl)."""
import collections
import os
import re
from . import common as C
from . import norm as N

AUTOMATED_PROJECT_PREFIXES = ()  # optionally set via CLI --exclude-project


def iter_transcripts(root):
    """Yield (path, project_slug, session_file_id, is_subagent) for every transcript, sorted for determinism."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for fn in sorted(filenames):
            if not fn.endswith(".jsonl"):
                continue
            path = os.path.join(dirpath, fn)
            rel = os.path.relpath(path, root)
            parts = rel.split(os.sep)
            project = parts[0]
            is_sub = "subagents" in parts[1:-1] or fn.startswith("agent-")
            yield path, project, fn[:-6], is_sub


def user_text(record):
    """Extract the user-visible text of a user-role record; None for pure tool_result records."""
    msg = record.get("message")
    if not isinstance(msg, dict):
        return None
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
            return None
        texts = [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
        return "\n".join(texts) if texts else None
    return None


def classify_user_record(record, is_subagent=False):
    msg = record.get("message") or {}
    content = msg.get("content")
    if isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return "tool_result", None
    if record.get("isCompactSummary"):
        return "compact_summary", None
    if record.get("isMeta"):
        return "meta", None
    text = user_text(record)
    kind = N.classify_user_text(text)
    if kind == "human" and (is_subagent or record.get("entrypoint") not in (None, "cli")):
        kind = "agent_authored"
    return kind, text


def iter_turns(root, include_text=False, exclude_projects=()):
    """Normalized turn stream for the `turns` subcommand."""
    for path, project, sid, is_sub in iter_transcripts(root):
        if any(project.startswith(p) for p in exclude_projects):
            continue
        for row in iter_file_turns(path, project, sid, is_sub, include_text):
            yield row


def iter_file_turns(path, project, sid, is_sub=False, include_text=False):
    """Turn rows of ONE transcript file (the unit a sectioner works on)."""
    if True:
        for index, d in enumerate(C.iter_jsonl(path)):
            t = d.get("type")
            base = {
                "source": "claude",
                "project": project,
                "session": d.get("sessionId") or sid,
                "file_id": sid,
                "subagent": is_sub,
                "record_index": index,
                "uuid": d.get("uuid"),
                "ts": C.to_iso(d.get("timestamp")),
                "entrypoint": d.get("entrypoint"),
                "git_branch": d.get("gitBranch"),
            }
            if t == "user":
                kind, text = classify_user_record(d, is_sub)
                row = dict(base, role="user", kind=kind)
                if kind == "tool_result":
                    blocks = [b for b in d["message"]["content"] if isinstance(b, dict) and b.get("type") == "tool_result"]
                    row["tool_results"] = len(blocks)
                    row["is_error"] = any(b.get("is_error") for b in blocks)
                    row["tool_use_ids"] = [b.get("tool_use_id") for b in blocks]
                else:
                    row["text_len"] = len(text or "")
                    if include_text and text is not None:
                        row["text"] = N.clean(text)
                    if kind == "human":
                        row["task_type"] = N.task_type(text)
                        row["correction_marker"] = N.has_correction_marker(text)
                        row["rule_like"] = N.is_rule_like(text)
                yield row
            elif t == "assistant":
                msg = d.get("message") or {}
                usage = msg.get("usage") or {}
                row = dict(
                    base,
                    role="assistant",
                    model=msg.get("model"),
                    effort=d.get("effort"),
                    stop_reason=msg.get("stop_reason"),
                    request_id=d.get("requestId"),
                    api_error=bool(d.get("isApiErrorMessage")),
                    retry_attempt=d.get("retryAttempt"),
                    tokens={
                        k: usage.get(k, 0) or 0
                        for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
                    },
                )
                blocks = msg.get("content") if isinstance(msg.get("content"), list) else []
                row["blocks"] = collections.Counter(b.get("type") for b in blocks if isinstance(b, dict))
                tool_uses = [b for b in blocks if isinstance(b, dict) and b.get("type") == "tool_use"]
                row["tool_uses"] = [
                    {"id": b.get("id"), "name": b.get("name"), "command_len": len(str((b.get("input") or {}).get("command", "")))}
                    for b in tool_uses
                ]
                if include_text:
                    row["text"] = "\n".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
                    # the command / prompt / path of each tool call (what a sectioner needs to see a commit or a spawn)
                    for tu, b in zip(row["tool_uses"], tool_uses):
                        inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                        arg = inp.get("command") or inp.get("prompt") or inp.get("description") or inp.get("file_path") or inp.get("subject")
                        if isinstance(arg, str):
                            tu["arg"] = arg[:400]
                yield row
            elif t in ("system", "queue-operation", "cost-state", "attachment"):
                row = dict(base, role="system", kind=t, subtype=d.get("subtype") or d.get("operation"))
                if t == "cost-state":
                    row["totalCostUSD"] = d.get("totalCostUSD")
                    row["totalDuration"] = d.get("totalDuration")
                yield row


GIT_REWORK = re.compile(r"\bgit\s+(revert|reset|checkout\s+--|restore|stash)\b")
TEST_CMD = re.compile(r"\b(pytest|unittest|npm\s+test|bun\s+test|cargo\s+test|go\s+test|make\s+test|vitest|jest)\b")
CODEX_SPAWN = re.compile(r"\bcodex\s+exec\b")


def session_metrics(root, exclude_projects=()):
    """Per top-level Claude session metrics (subagent files folded into their parent session)."""
    sessions = {}
    for path, project, sid, is_sub in iter_transcripts(root):
        if any(project.startswith(p) for p in exclude_projects):
            continue
        parent_id = os.path.basename(os.path.dirname(os.path.dirname(path))) if is_sub else sid
        s = sessions.get(parent_id)
        if s is None:
            s = sessions[parent_id] = {
                "session": parent_id,
                "project": project,
                "entrypoint": None,
                "files": 0,
                "bytes": 0,
                "subagent_files": 0,
                "span": C.MinMax(),
                "human_prompts": 0,
                "correction_prompts": 0,
                "rule_like_prompts": 0,
                "interrupts": 0,
                "slash_commands": 0,
                "compactions": 0,
                "assistant_msgs": 0,
                "api_errors": 0,
                "retries": 0,
                "tool_calls": 0,
                "tools": collections.Counter(),
                "tool_errors": 0,
                "tool_denials": 0,
                "bash_commands": 0,
                "bash_repeats": 0,
                "test_runs": 0,
                "test_failures": 0,
                "test_fail_then_pass": 0,
                "_test_failed_open": False,
                "git_rework_cmds": 0,
                "codex_spawns": 0,
                "codex_spawn_ts": [],
                "agent_spawns": 0,
                "models": collections.Counter(),
                "input_tokens": 0,
                "output_tokens": 0,
                "cache_read": 0,
                "cache_create": 0,
                "cost_usd": None,
                "task_types": collections.Counter(),
                "_cmds": collections.Counter(),
                "_tool_by_id": {},
            }
        s["files"] += 1
        s["bytes"] += os.path.getsize(path)
        if is_sub:
            s["subagent_files"] += 1
        for d in C.iter_jsonl(path):
            t = d.get("type")
            ts = d.get("timestamp")
            if ts:
                s["span"].add(ts)
            if s["entrypoint"] is None and d.get("entrypoint"):
                s["entrypoint"] = d.get("entrypoint")
            if d.get("toolDenialKind"):
                s["tool_denials"] += 1
            if t == "user":
                kind, text = classify_user_record(d, is_sub)
                if kind == "tool_result":
                    for b in d["message"]["content"]:
                        if isinstance(b, dict) and b.get("type") == "tool_result":
                            info = s["_tool_by_id"].pop(b.get("tool_use_id"), None)
                            if b.get("is_error"):
                                s["tool_errors"] += 1
                                if info and info.get("test"):
                                    s["test_failures"] += 1
                                    s["_test_failed_open"] = True
                            elif info and info.get("test") and s["_test_failed_open"]:
                                s["test_fail_then_pass"] += 1
                                s["_test_failed_open"] = False
                elif kind == "human":
                    s["human_prompts"] += 1
                    s["task_types"][N.task_type(text)] += 1
                    if N.has_correction_marker(text):
                        s["correction_prompts"] += 1
                    if N.is_rule_like(text):
                        s["rule_like_prompts"] += 1
                elif kind == "interrupt":
                    s["interrupts"] += 1
                elif kind == "slash_command":
                    s["slash_commands"] += 1
                elif kind == "compact_summary":
                    s["compactions"] += 1
            elif t == "assistant":
                msg = d.get("message") or {}
                s["assistant_msgs"] += 1
                if d.get("isApiErrorMessage"):
                    s["api_errors"] += 1
                if d.get("retryAttempt"):
                    s["retries"] += 1
                if msg.get("model"):
                    s["models"][msg["model"]] += 1
                u = msg.get("usage") or {}
                s["input_tokens"] += u.get("input_tokens", 0) or 0
                s["output_tokens"] += u.get("output_tokens", 0) or 0
                s["cache_read"] += u.get("cache_read_input_tokens", 0) or 0
                s["cache_create"] += u.get("cache_creation_input_tokens", 0) or 0
                for b in msg.get("content") if isinstance(msg.get("content"), list) else []:
                    if not isinstance(b, dict) or b.get("type") != "tool_use":
                        continue
                    name = b.get("name")
                    s["tool_calls"] += 1
                    s["tools"][name] += 1
                    info = {"name": name}
                    if name in ("Agent", "Task"):
                        s["agent_spawns"] += 1
                    if name == "Bash":
                        cmd = str((b.get("input") or {}).get("command", ""))
                        s["bash_commands"] += 1
                        s["_cmds"][cmd] += 1
                        if GIT_REWORK.search(cmd):
                            s["git_rework_cmds"] += 1
                        if TEST_CMD.search(cmd):
                            s["test_runs"] += 1
                            info["test"] = True
                        if CODEX_SPAWN.search(cmd):
                            s["codex_spawns"] += 1
                            s["codex_spawn_ts"].append(C.to_iso(ts))
                    s["_tool_by_id"][b.get("id")] = info
            elif t == "cost-state":
                s["cost_usd"] = d.get("totalCostUSD")
    out = []
    for s in sessions.values():
        s["bash_repeats"] = sum(c - 1 for c in s["_cmds"].values() if c > 1)
        del s["_cmds"]
        del s["_tool_by_id"]
        del s["_test_failed_open"]
        span = s.pop("span").as_dict()
        s["first"], s["last"] = span["first"], span["last"]
        a, b = C.iso_to_epoch(span["first"]), C.iso_to_epoch(span["last"])
        s["wall_seconds"] = (b - a) if (a is not None and b is not None) else None
        denom = s["cache_read"] + s["cache_create"] + s["input_tokens"]
        s["cache_hit_rate"] = (s["cache_read"] / denom) if denom else None
        s["tools"] = dict(s["tools"])
        s["models"] = dict(s["models"])
        s["task_types"] = dict(s["task_types"])
        out.append(s)
    out.sort(key=lambda x: x["first"] or "")
    return out
