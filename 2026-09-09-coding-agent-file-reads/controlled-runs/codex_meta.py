"""Print metadata and token counters from a local Codex rollout without its text."""
import json
import sys


def main(path):
    meta, usage, calls, models = {}, None, 0, set()
    for line in open(path, errors="replace"):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        payload = row.get("payload", {})
        if row.get("type") == "session_meta":
            meta = payload
        elif row.get("type") == "turn_context":
            models.add(payload.get("model"))
        elif row.get("type") == "response_item" and payload.get("type") in ("function_call", "custom_tool_call"):
            calls += 1
        elif row.get("type") == "event_msg" and payload.get("type") == "token_count":
            usage = (payload.get("info") or {}).get("total_token_usage", usage)
    print(json.dumps({"thread": meta.get("id"), "models": sorted(model for model in models if model),
                      "tool_calls": calls, "total_token_usage": usage}, indent=2))


if __name__ == "__main__":
    main(sys.argv[1])
