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
    start=$(date +%s.%N)
    "$CLAUDE_BIN" -p "$(sed "s|{REPO}|$TARGET_REPO|g" "$ROOT/$question.prompt")" --output-format json > "$RUNS/$question.cc$attempt.json" 2> "$RUNS/$question.cc$attempt.stderr"
    status=$?
    end=$(date +%s.%N)
    session=$(python3 -c "import json; print(json.load(open('$RUNS/$question.cc$attempt.json')).get('session_id', ''))" 2>/dev/null || true)
    printf '%s\tcc%s\t%s\t%s\t%s\t%s\n' "$question" "$attempt" "$start" "$end" "$status" "$session" | tee -a "$LOG"
    find "$HOME/.codex/sessions" -name 'rollout-*.jsonl' | sort > "$RUNS/$question.codex$attempt.before"
    start=$(date +%s.%N)
    sed "s|{REPO}|$TARGET_REPO|g" "$ROOT/$question.prompt" | "$CODEX_BIN" exec - -C "$TARGET_REPO" --skip-git-repo-check > "$RUNS/$question.codex$attempt.out" 2>&1
    status=$?
    end=$(date +%s.%N)
    find "$HOME/.codex/sessions" -name 'rollout-*.jsonl' | sort > "$RUNS/$question.codex$attempt.after"
    rollout=$(comm -13 "$RUNS/$question.codex$attempt.before" "$RUNS/$question.codex$attempt.after" | tr '\n' ',')
    printf '%s\tcodex%s\t%s\t%s\t%s\t%s\n' "$question" "$attempt" "$start" "$end" "$status" "$rollout" | tee -a "$LOG"
  done
done
