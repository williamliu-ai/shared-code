#!/usr/bin/env bash
set -euo pipefail

SEEDS=(
  "seeds/gsm8k-test-1011.json"
  "seeds/tank-control.json"
)

GENERATORS=(
  "codex:gpt-6.2-sol"
  "gemini:Gemini 4 Neon (Medium)"
)

MASK_MODELS=(
  "ollama:qwen3.6:27b"
  "ollama:gemma4:26b"
  "ollama:glm-4.7-flash"
  "ollama:qwen3.5:9b"
  "codex:gpt-6.2-sol"
)

slug_of() {
  python3 -c "import sys, models; print(models.model_slug(sys.argv[1]))" "$1"
}

seed_id_of() {
  python3 -c "import json, sys; print(json.load(open(sys.argv[1]))['id'])" "$1"
}

for seed_path in "${SEEDS[@]}"; do
  sid="$(seed_id_of "$seed_path")"

  for gen_spec in "${GENERATORS[@]}"; do
    mslug="$(slug_of "$gen_spec")"
    python3 generate.py \
      --seed "$seed_path" \
      --model "$gen_spec" \
      --out "results/generations/${sid}/${mslug}.json"
  done

  for mask_spec in "${MASK_MODELS[@]}"; do
    mslug="$(slug_of "$mask_spec")"
    python3 mask_probe.py \
      --seed "$seed_path" \
      --model "$mask_spec" \
      --out "results/masking/${sid}/${mslug}.json"
  done
done

python3 report.py
