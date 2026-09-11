"""Render the checked-in aggregate rows as a Markdown table."""
import json
import os


HERE = os.path.dirname(os.path.abspath(__file__))
FIELDS = ("question", "run", "model", "wall_s", "tool_calls", "reads", "targeted_reads", "whole_over_350",
          "read_bytes", "files_read", "uncached_input", "cached_input", "output_tokens", "cost_usd", "correctness")


def main():
    rows = json.load(open(os.path.join(HERE, "rows.json")))
    print("| " + " | ".join(FIELDS) + " |")
    print("|" + "|".join("---" for _ in FIELDS) + "|")
    for row in rows:
        print("| " + " | ".join(str(row.get(field, "—")) for field in FIELDS) + " |")


if __name__ == "__main__":
    main()
