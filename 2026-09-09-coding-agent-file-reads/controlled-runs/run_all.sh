#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")" && pwd)
TARGET_REPO=${TARGET_REPO:?Set TARGET_REPO to the repository to inspect}
CLAUDE_BIN=${CLAUDE_BIN:-claude}
CODEX_BIN=${CODEX_BIN:-codex}
RUNS=${RUNS:-$ROOT/runs}
mkdir -p "$RUNS"
cd "$TARGET_REPO"
LOG=$RUNS/timing.tsv
: > "$LOG"
for question in q1 q2 q3; do
  for attempt in 1 2; do
    start=$(python3 -c 'import time; print(time.monotonic())')
    "$CLAUDE_BIN" -p "$(sed "s|{REPO}|$TARGET_REPO|g" "$ROOT/$question.prompt")" --output-format json > "$RUNS/$question.cc$attempt.json" 2> "$RUNS/$question.cc$attempt.stderr"
    status=$?
    elapsed=$(python3 -c 'import sys, time; print(time.monotonic() - float(sys.argv[1]))' "$start")
    printf '%s\tcc%s\t%s\t%s\n' "$question" "$attempt" "$elapsed" "$status" | tee -a "$LOG"
    start=$(python3 -c 'import time; print(time.monotonic())')
    sed "s|{REPO}|$TARGET_REPO|g" "$ROOT/$question.prompt" | "$CODEX_BIN" exec - -C "$TARGET_REPO" > "$RUNS/$question.codex$attempt.out" 2>&1
    status=$?
    elapsed=$(python3 -c 'import sys, time; print(time.monotonic() - float(sys.argv[1]))' "$start")
    printf '%s\tcodex%s\t%s\t%s\n' "$question" "$attempt" "$elapsed" "$status" | tee -a "$LOG"
  done
done
