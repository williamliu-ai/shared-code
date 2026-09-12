"""Codex CLI rollout reader (~/.codex/sessions/YYYY/MM/DD/rollout-*.jsonl)."""
import collections
import os
from . import common as C
from . import norm as N


def iter_rollouts(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for fn in sorted(filenames):
            if fn.endswith(".jsonl"):
                yield os.path.join(dirpath, fn)


def _find_key(obj, key, depth=0):
    if depth > 6:
        return None
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            r = _find_key(v, key, depth + 1)
            if r is not None:
                return r
    return None


def _source_label(source):
    if isinstance(source, str):
        return source
    if isinstance(source, dict):
        sub = source.get("subagent")
        if isinstance(sub, str):
            return "subagent:" + sub
        if isinstance(sub, dict):
            return "subagent:" + next(iter(sub.keys()), "unknown")
    return "unknown"


def file_summary(path, include_prompts=False):
    """Stream one rollout; return a metadata-only summary (plus prompt rows if include_prompts)."""
    s = {
        "path_rel": None,
        "thread_id": None,
        "cwd": None,
        "source": None,
        "originator": None,
        "cli_version": None,
        "parent_thread_id": None,
        "model": None,
        "effort": None,
        "approval_policy": None,
        "first": None,
        "last": None,
        "records": 0,
        "bytes": os.path.getsize(path),
        "user_messages": 0,
        "human_prompts": 0,
        "agent_authored_prompts": 0,
        "assistant_messages": 0,
        "function_calls": 0,
        "custom_tool_calls": 0,
        "tool_names": collections.Counter(),
        "task_complete": 0,
        "turn_aborted": 0,
        "compactions": 0,
        "sub_agent_events": 0,
        "web_searches": 0,
        "tokens": None,
        "prompts": [],
    }
    span = C.MinMax()
    stats = {}
    for d in C.iter_jsonl(path, stats):
        t = d.get("type")
        p = d.get("payload") if isinstance(d.get("payload"), dict) else {}
        ts = d.get("timestamp")
        if ts:
            span.add(ts)
        if t == "session_meta":
            s["thread_id"] = p.get("id")
            s["cwd"] = p.get("cwd")
            s["source"] = _source_label(p.get("source"))
            s["originator"] = p.get("originator")
            s["cli_version"] = p.get("cli_version")
            s["parent_thread_id"] = _find_key(p.get("source"), "parent_thread_id")
        elif t == "turn_context":
            s["model"] = p.get("model") or s["model"]
            s["effort"] = p.get("effort") or s["effort"]
            s["approval_policy"] = p.get("approval_policy") or s["approval_policy"]
        elif t == "response_item":
            payload_type = p.get("type")
            if payload_type == "message":
                role = p.get("role")
                if role == "assistant":
                    s["assistant_messages"] += 1
            elif payload_type == "function_call":
                s["function_calls"] += 1
                s["tool_names"]["function_call:" + str(p.get("name"))] += 1
            elif payload_type == "custom_tool_call":
                s["custom_tool_calls"] += 1
                s["tool_names"]["custom_tool_call:" + str(p.get("name"))] += 1
            elif payload_type == "web_search_call":
                s["web_searches"] += 1
        elif t == "event_msg":
            payload_type = p.get("type")
            if payload_type == "user_message":
                s["user_messages"] += 1
                text = p.get("message", "")
                kind = N.classify_user_text(text)
                if kind == "human" and s["source"] != "cli":
                    kind = "agent_authored"
                if kind == "human":
                    s["human_prompts"] += 1
                elif kind == "agent_authored":
                    s["agent_authored_prompts"] += 1
                if include_prompts and kind in ("human", "agent_authored"):
                    s["prompts"].append({"ts": C.to_iso(ts), "kind": kind, "text": N.clean(text)})
            elif payload_type == "token_count":
                info = p.get("info") or {}
                tot = info.get("total_token_usage")
                if isinstance(tot, dict):
                    s["tokens"] = {k: v for k, v in tot.items() if isinstance(v, (int, float))}
            elif payload_type == "task_complete":
                s["task_complete"] += 1
            elif payload_type == "turn_aborted":
                s["turn_aborted"] += 1
            elif payload_type == "context_compacted":
                s["compactions"] += 1
            elif payload_type == "sub_agent_activity":
                s["sub_agent_events"] += 1
        elif t == "compacted":
            s["compactions"] += 1
    s["records"] = stats.get("records", 0)
    s["bad_lines"] = stats.get("bad_lines", 0)
    sp = span.as_dict()
    s["first"], s["last"] = sp["first"], sp["last"]
    a, b = C.iso_to_epoch(sp["first"]), C.iso_to_epoch(sp["last"])
    s["duration_seconds"] = (b - a) if (a is not None and b is not None) else None
    s["tool_names"] = dict(s["tool_names"])
    if not include_prompts:
        del s["prompts"]
    return s


def iter_turns(path, include_text=False):
    """Normalized per-record turn stream for one rollout (the same row shape as claude.iter_turns as far as
    the record kinds overlap): user prompts, assistant messages, tool calls, and the structural events a
    sectioner needs (task start/complete, compaction, sub-agent activity)."""
    thread, cwd, source, model = None, None, None, None
    for index, d in enumerate(C.iter_jsonl(path)):
        t = d.get("type")
        p = d.get("payload") if isinstance(d.get("payload"), dict) else {}
        base = {"source": "codex", "record_index": index, "ts": C.to_iso(d.get("timestamp"))}
        if t == "session_meta":
            thread, cwd = p.get("id"), p.get("cwd")
            source = _source_label(p.get("source"))
        base.update(session=thread, project=C.strip_home(cwd), codex_source=source)
        if t == "session_meta":
            yield dict(base, role="system", kind="session_meta")
        elif t == "turn_context":
            model = p.get("model") or model
            yield dict(base, role="system", kind="turn_context", model=model)
        elif t == "compacted":
            yield dict(base, role="system", kind="compaction")
        elif t == "event_msg":
            payload_type = p.get("type")
            if payload_type == "user_message":
                text = p.get("message", "")
                kind = N.classify_user_text(text)
                if kind == "human" and source != "cli":
                    kind = "agent_authored"
                row = dict(base, role="user", kind=kind, text_len=len(text or ""))
                if include_text:
                    row["text"] = N.clean(text)
                yield row
            elif payload_type in ("task_started", "task_complete", "turn_aborted", "context_compacted", "sub_agent_activity"):
                yield dict(base, role="system", kind={"context_compacted": "compaction"}.get(payload_type, payload_type))
        elif t == "response_item":
            payload_type = p.get("type")
            if payload_type == "message" and p.get("role") == "assistant":
                row = dict(base, role="assistant", model=model, tokens=None, tool_uses=[])
                if include_text:
                    row["text"] = "\n".join(c.get("text", "") for c in (p.get("content") or []) if isinstance(c, dict) and isinstance(c.get("text"), str))
                yield row
            elif payload_type in ("function_call", "custom_tool_call"):
                tu = {"id": p.get("call_id"), "name": p.get("name"), "command_len": len(str(p.get("arguments") or p.get("input") or ""))}
                if include_text:
                    arg = p.get("arguments") if payload_type == "function_call" else p.get("input")
                    if isinstance(arg, str):
                        try:
                            parsed = __import__("json").loads(arg)
                            if isinstance(parsed, dict):
                                arg = parsed.get("cmd") or parsed.get("command") or parsed.get("args") or arg
                                if isinstance(arg, list):
                                    arg = " ".join(str(x) for x in arg)
                        except ValueError:
                            pass
                    if isinstance(arg, str):
                        tu["arg"] = arg[:400]
                yield dict(base, role="assistant", model=model, tokens=None, tool_uses=[tu])
