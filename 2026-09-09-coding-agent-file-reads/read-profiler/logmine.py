#!/usr/bin/env python3
"""Profile file-read tool results in local Claude Code or Codex logs."""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from logmine_lib import common as C
from logmine_lib import reads as R


def main(argv=None):
    parser = argparse.ArgumentParser(prog="logmine")
    sub = parser.add_subparsers(dest="command", required=True)
    reads = sub.add_parser("reads", help="profile file reads in local agent logs")
    defaults = C.default_roots()
    reads.add_argument("--source", default="claude", choices=("claude", "codex"))
    reads.add_argument("--claude-root", default=defaults["claude_root"])
    reads.add_argument("--codex-root", default=defaults["codex_root"])
    reads.add_argument("--thresholds", default="200,350,500,1000")
    reads.add_argument("--rows", action="store_true")
    reads.add_argument("--exclude-project", action="append", default=[])
    reads.add_argument("--out")
    reads.add_argument("--pretty", action="store_true")
    args = parser.parse_args(argv)
    result = R.profile(
        {"claude_root": args.claude_root, "codex_root": args.codex_root}, args.source,
        tuple(int(value) for value in args.thresholds.split(",")), tuple(args.exclude_project), args.rows,
    )
    text = json.dumps(result, indent=2 if args.pretty else None) + "\n"
    if args.out:
        with open(args.out, "w") as handle:
            handle.write(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
