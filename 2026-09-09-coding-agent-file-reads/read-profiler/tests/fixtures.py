"""Synthetic fixtures for read-profile tests; no real log data is used."""
import json
import os


def _w(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")


def claude_user(sid, text, ts, uuid, entrypoint="cli", **extra):
    row = {"type": "user", "sessionId": sid, "uuid": uuid, "timestamp": ts, "entrypoint": entrypoint,
           "message": {"role": "user", "content": text}}
    row.update(extra)
    return row


def claude_tool_result(sid, ts, uuid, tool_use_id, is_error=False):
    return {"type": "user", "sessionId": sid, "uuid": uuid, "timestamp": ts, "entrypoint": "cli",
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_use_id,
            "is_error": is_error, "content": "output"}]}}


def claude_assistant(sid, ts, uuid, blocks, model="demo-model", usage=None, **extra):
    usage = usage or {"input_tokens": 10, "output_tokens": 20, "cache_read_input_tokens": 100,
                      "cache_creation_input_tokens": 5}
    row = {"type": "assistant", "sessionId": sid, "uuid": uuid, "timestamp": ts, "entrypoint": "cli",
           "message": {"role": "assistant", "model": model, "content": blocks, "usage": usage,
                       "stop_reason": "end_turn"}}
    row.update(extra)
    return row


def bash_use(tid, command):
    return {"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": command}}
