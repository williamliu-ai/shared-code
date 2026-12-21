# Seed-Data Misuse Probes

Reproducible tests for synthetic data generation and contamination/memorization probing on math word-problem seeds.

## What the study does

1. **Synthetic generation (Methods 1–7):** Tests how seven common synthetic-data transformations (`paraphrase`, `template`, `back-translation`, `evolve-deeper`, `inspired-new`, `format-change`, `code-task`) preserve the arithmetic operation chain, shared numbers, and gold answer of a seed.
2. **Chunk masking probes (Method 8):**
   - **A1 (Prefix completion):** Reveals 40%, 60%, or 80% of the question words and measures exact match, normalized edit similarity, near match (>= 0.90), and answer recovery.
   - **A2 (Premise masking):** Replaces one premise-bearing numeric span at a time with `[REMOVED]`, alongside intact and full-information counterfactual controls, and classifies responses into appropriate abstention, original-answer recovery, other unsupported numeric answer, or invalid.

### Probe protocol

- **A1 (prefix completion):** Runs on local Ollama with `think: false`, `num_predict: 2048` (600 s timeout), and the A1 JSON Schema in Ollama's `format` field, since A1 probes direct text continuation and immediate answer recall rather than multi-step reasoning. A1 parsing remains strict on the raw `response` text (Markdown fences are rejected as malformed).
- **A2 (intact, masked, and counterfactual solve probes):** Runs on local Ollama with `think: true`, **no** `format` parameter, `num_predict: 16384`, and an 1800 s timeout:
  - **Measured Ollama `think` + `format` conflict:** On this Ollama build, sending `think: true` together with `format` (JSON Schema or `"json"`) returns an empty `response` for `qwen3.5:9b` and wrong answers for `gemma4:26b`. Sending `think: true` without `format` gives reasoning models the thinking budget needed for multi-step arithmetic without triggering that conflict, though `gemma4:26b` sometimes wraps its JSON reply in ```` ```json ```` fences.
  - **A2 parsing and categories:** The A2 parser accepts either a raw single JSON object or a reply that is exactly one fenced ```` ```json ```` / ```` ``` ```` block with only whitespace outside it (setting `fenced: true` on the score; fenced A2 counts per model are reported in `results/summary.md`). All schema rules (exact keys, no duplicate keys, and strict value types) remain enforced. The same A2 parser applies to every provider (local and hosted), so the same reply format earns the same score whichever model wrote it. An empty `response` with non-empty `thinking` is categorized as `empty_after_thinking` and kept in the denominator.
- **Hosted CLI adapters:** `codex` and `gemini` (`agy -p`) ignore `json_schema`, `think`, and `num_predict` (recorded in per-probe `adapter_settings`).

### Hosted agents and tools

- **Measured Codex web search with default tools:** With default tools enabled, the Codex A1 probe ran 2 `web_search` and 3 `command_execution` items, located the GSM8K file online, and returned its continuation ([inputs/evidence-codex-tools-on.jsonl](inputs/evidence-codex-tools-on.jsonl), redacted by hand to event types and agent messages).
- **Codex tool-disabling flags and JSONL monitoring:** Running Codex with `--json --skip-git-repo-check --ignore-user-config -C <tmpdir> -s read-only -m <model> -c model_reasoning_effort=medium -c web_search="disabled" --disable shell_tool --disable unified_exec --disable browser_use --disable apps --disable in_app_browser` produced no tool calls ([inputs/evidence-codex-tools-off.jsonl](inputs/evidence-codex-tools-off.jsonl), redacted by hand to event types and agent messages). `models.py` parses the `codex exec --json` stdout stream (including partial output on timeout), counts any `item.started` or `item.completed` item whose `type` is not `agent_message` or `reasoning` (deduped by `item.id` when present) as a tool event, saves the parsed `events` summary, and sets `error = "tool_used"` (taking precedence over exit/timeout errors while keeping both in the error text). `mask_probe.py` classifies any probe with tool events as `response_category: "tool_used"` and scores it as invalid (kept in the denominator), `mask_probe.py --rescore` recounts `tool_events` from saved `events`, and `report.py` reports `tool_used` counts per model.
- **Why Gemini is excluded from masking:** The Gemini/Antigravity CLI (`agy -p`) has no option to disable tools and its JSON output does not show tool use; in testing it quoted the GSM8K item's last sentence verbatim ([inputs/evidence-gemini-tools.json](inputs/evidence-gemini-tools.json), redacted by hand to event types and agent messages), so model memory and search cannot be separated. Accordingly, `models.py` records `tools: "cannot be disabled or observed in this CLI"` on the Gemini adapter, and `run_all.sh` excludes Gemini from `MASK_MODELS` while keeping it in `GENERATORS` (`generate.py` still uses both).

## Seeds

1. **GSM8K test row 1011 (`seeds/gsm8k-test-1011.json`):** Zero-based row 1011 (1-based line 1012) from OpenAI GSM8K `main/test` (106 words, 8 non-empty solution lines before `####`), selected deterministically as the longest question with at least 8 non-empty solution lines before `####`. Gold answer: `6000`.
   - Pinned row: [GSM8K test.jsonl#L1012](https://github.com/openai/grade-school-math/blob/3101c7d5072418e28b9008a6636bde82a006892c/grade_school_math/data/test.jsonl#L1012)
   - License: [MIT License](https://github.com/openai/grade-school-math/blob/3101c7d5072418e28b9008a6636bde82a006892c/LICENSE), copyright (c) 2021 OpenAI.
2. **Cistern (`seeds/tank-control.json`):** An original, unpublished 107-word control authored for this study to match the length, two-person/two-day four-fraction structure, and 8-step arithmetic chain of GSM8K test row 1011. Gold answer: `11400`.

## How to run

Requires Python 3 (standard library only).

```bash
# Verify deterministic GSM8K seed selection (and SHA-256)
python3 select_gsm8k.py

# Run unit tests
python3 -m unittest discover -s tests

# Run the full generation and masking suite (requires local Ollama / CLI adapters)
bash run_all.sh

# Aggregate results into results/summary.json and results/summary.md
python3 report.py
```

## Solve probe

The solve probe measures cold accuracy and exposure gains on the same two seeds and 28 generated variants. C1 shows the target variant’s seed with its gold solution. C2 substitutes the unrelated worked example from [GSM8K test row 965](https://github.com/openai/grade-school-math/blob/3101c7d5072418e28b9008a6636bde82a006892c/grade_school_math/data/test.jsonl#L966) (zero-based). The control was selected from the pinned, checksum-verified test file by minimizing the distance from 107 question words, with ties resolved by lowest index. Eligible rows omit the words water, tank, cistern, and fraction from the question, have no slash in the solution, and contain at least three GSM8K calculator annotations multiplying two integers. Row 965 has three rate × time products and combines the signed distances.

Run from this directory with the five models installed in local Ollama and the Codex CLI available for independent gold checking.

```bash
python3 solve_probe.py preflight
python3 solve_probe.py gold
python3 solve_probe.py calibration  # Optional unconstrained format check
python3 solve_probe.py pilot
python3 solve_probe.py full
python3 solve_probe_report.py
```

The scored grid reuses the structured pilot calls and contains 2,250 local replies. Local decoding uses `think: false`, temperature 0.7, five fixed sampling seeds, and a numeric JSON schema. The first pilot also ran without the schema and is saved as calibration. Strict parsing counts invalid replies as wrong. Tool-disabled Codex checks the 28 variant answers once each. A numeric answer is scored only after agreement, including numeric values resolved from multiple-choice options. See [the report](results/solve_probe/summary.md) for results, exclusions, and the bootstrap analysis. In-context exposure is a proxy for training exposure.

### Run 2 (cloud models, working shown)

Run 1 (local models, JSON answer only) is archived in `results/solve_probe/r1-local-answer-only/` and is invalid for the main question: no model could show working and cold accuracy was 0%. Run 2 uses cloud solvers only (two Codex models and two Gemini models, no Claude and no local model), asks for working and a last line `Final answer: <number>`, and runs the seeds plus only the variants whose validated answer differs from their seed's. Two samples per cell, C0/C1/C2 as above.

```bash
python3 solve_probe.py archive-r1     # move Run 1 raw rows and summaries into the archive
python3 solve_probe.py r2-count       # exact Run 2 call count (for the spend gate)
python3 solve_probe.py r2-pilot       # 2 seeds x C0 x 1 sample per model
python3 solve_probe.py r2-full [--model <spec>]   # resumable, writes results/solve_probe/raw-r2.jsonl
python3 solve_probe_report.py         # results/solve_probe/summary.md (Run 2, then Run 1)
```

## Masking method citations

- **Wu et al. (2025):** *Reasoning or Memorization? Unreliable Results of Reinforcement Learning Due to Data Contamination* ([arXiv 2507.10532](https://arxiv.org/abs/2507.10532)) — 40%/60%/80% prefix completion and answer recovery.
- **Golchin & Surdeanu (2024):** *Time Travel in LLMs: Tracing Data Contamination in Large Language Models* ([arXiv 2308.08493](https://arxiv.org/abs/2308.08493)) — exact and near-exact continuation matching.
- **Deng et al. (2023/2024):** *Investigating Data Contamination in Modern Benchmarks for Large Language Models* ([arXiv 2311.09783](https://arxiv.org/abs/2311.09783)) — slot-guessing / masked-token recall.
- **Xu et al. (2024):** *Benchmarking Benchmark Leakage in Large Language Models* ([arXiv 2404.18824](https://arxiv.org/abs/2404.18824)) — prefix-cut continuation probing.
- **Fan et al. (2025):** *Missing Premise exacerbates Overthinking: Are Reasoning Models losing Critical Thinking Skill?* ([arXiv 2504.06514](https://arxiv.org/abs/2504.06514)) — premise removal and abstention vs. unsupported answer recovery.

## Limits

- **Small seed count:** Results reflect two individual items (one GSM8K row and one length-matched authored control), not a benchmark-wide rate.
- **Hosted CLI protocol deviations:** Local Ollama runs with `temperature: 0` and `seed: 0` (`think: false`, `num_predict: 2048` for generation and A1 probes, plus `format` JSON Schema on A1; `think: true`, no `format`, `num_predict: 16384`, 1800 s timeout for A2 probes). Hosted CLIs (`codex` and `gemini` via `agy -p`) run in a fresh empty temporary directory (`cwd` and `-C <tmpdir>` for `codex`) and ignore per-probe `json_schema`, `think`, and `num_predict`; `codex` pins `-c model_reasoning_effort=medium` with tools disabled and JSONL tool-event monitoring, while `gemini` encodes effort in the model label with tools that cannot be disabled or observed (and is therefore excluded from masking). Exact model snapshots, decoding settings, and output budgets remain provider-controlled.
- **Generation and masking sample count:** Each generation or masking call uses a single deterministic or first-pass decode where supported.
- **Behavioral evidence only:** Prefix completion and unsupported answer recovery describe model behavior under these prompts and decoding settings; they are not standalone proof of training-set contamination.
- **Structure check heuristic:** The structure check is a heuristic over free-text solution steps; unusual notation can change its result. Every item's extracted `ops` sequence and `parse_fallback` flag are printed in `results/summary.md` for audit.

## Results

Generation and masking tables: `results/summary.md` (generated by `report.py` from the raw JSON in `results/`). Main results from the committed run:

- **Generation:** both generators kept the seed's answer on paraphrase and back-translation for both seeds. On the GSM8K seed, the Codex and Gemini template items both use capacity 24,000, fractions 1/5, 5/8, 3/4, 2/5 and answer 11,400, which is also the control seed `tank-control` (written with Gemini for this study). Treat the control as a text-recall control only, not as an independent item. Both generators also wrote the same evolve item (an overnight leak of one-fifth, answer 7,575).
- **A1 prefix completion:** no model reproduced the hidden part of the GSM8K item (no exact or near match at 40%, 60% or 80%). Mean similarity on GSM8K was close to the control's.
- **A2 premise masking:** qwen3.6:27b, gemma4:26b and qwen3.5:9b solved the intact GSM8K item (6000), answered `insufficient` on all five masks, and solved all five counterfactuals. Codex marked the intact GSM8K item `insufficient`, so its abstentions carry no signal. glm-4.7-flash reached the output limit on every A2 prompt (all invalid). qwen3.5:9b returned malformed replies on the control seed.
- **Tools:** an earlier Codex run with default tools used web search and retrieved the GSM8K item. Those results are not included. The committed Codex runs had tools disabled, and the event log shows no tool events.
