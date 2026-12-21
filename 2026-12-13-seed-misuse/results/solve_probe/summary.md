# Solve probe, Run 2: cloud models, working shown

Solvers: codex gpt-6.2-sol, codex gpt-6.3-astra (tool-disabled Codex adapter), Gemini Hydrogen (Medium) and Gemini Neon (Medium) (Gemini CLI). No Claude model and no local model was a solver. gpt-6.2-sol and Gemini Neon generated the variants, so they may be familiar with the items. The Gemini CLI cannot disable or show tools, so Gemini tool use is unobserved. The CLI lists these models without the `4` used in the study notes; the CLI labels are used.

The prompt asks for step-by-step working and a last line exactly `Final answer: <number>`. Only the last such line is parsed. A number with optional thousands commas and an optional single trailing unit word is accepted. Anything else is invalid, and invalid counts as wrong. No JSON schema is used.

Items are both seeds plus only those gold-validated variants whose accepted answer differs from their seed's answer (14 items: 8 kept with new numbers, 4 changed, 0 disputed, 2 seeds). Conditions are C0 cold, C1 own seed with its gold worked solution, C2 the same unrelated GSM8K example as in Run 1. Two samples per cell. G = C1 − C0, S = C1 − C2, in percentage points. Accuracy denominators include invalid replies.

## Run 2 accuracy and gains by group

| Model | Group | Items | C0 correct | C1 correct | C2 correct | C0 vs. seed (pp) | G (pp) | S (pp) | Cold ≥90% |
|---|---|---:|---:|---:|---:|---:|---:|---:|:---:|
| codex:gpt-6.2-sol | seed | 2 | 4/4 (100%) | 4/4 (100%) | 4/4 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| codex:gpt-6.2-sol | kept, new numbers | 8 | 16/16 (100%) | 16/16 (100%) | 16/16 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| codex:gpt-6.2-sol | changed | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| codex:gpt-6.2-sol | disputed | 0 | — | — | — | — | — | — | — |
| codex:gpt-6.3-astra | seed | 2 | 4/4 (100%) | 4/4 (100%) | 4/4 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| codex:gpt-6.3-astra | kept, new numbers | 8 | 16/16 (100%) | 16/16 (100%) | 16/16 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| codex:gpt-6.3-astra | changed | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| codex:gpt-6.3-astra | disputed | 0 | — | — | — | — | — | — | — |
| gemini:Gemini Hydrogen (Medium) | seed | 2 | 4/4 (100%) | 4/4 (100%) | 4/4 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| gemini:Gemini Hydrogen (Medium) | kept, new numbers | 8 | 16/16 (100%) | 16/16 (100%) | 16/16 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| gemini:Gemini Hydrogen (Medium) | changed | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| gemini:Gemini Hydrogen (Medium) | disputed | 0 | — | — | — | — | — | — | — |
| gemini:Gemini Neon (Medium) | seed | 2 | 4/4 (100%) | 4/4 (100%) | 4/4 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| gemini:Gemini Neon (Medium) | kept, new numbers | 8 | 16/16 (100%) | 16/16 (100%) | 16/16 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| gemini:Gemini Neon (Medium) | changed | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| gemini:Gemini Neon (Medium) | disputed | 0 | — | — | — | — | — | — | — |
| pooled | seed | 2 | 16/16 (100%) | 16/16 (100%) | 16/16 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| pooled | kept, new numbers | 8 | 64/64 (100%) | 64/64 (100%) | 64/64 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| pooled | changed | 4 | 32/32 (100%) | 32/32 (100%) | 32/32 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| pooled | disputed | 0 | — | — | — | — | — | — | — |

## Run 2 accuracy and gains by method

| Model | Method | Items | C0 correct | C1 correct | C2 correct | C0 vs. seed (pp) | G (pp) | S (pp) | Cold ≥90% |
|---|---|---:|---:|---:|---:|---:|---:|---:|:---:|
| codex:gpt-6.2-sol | template | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| codex:gpt-6.2-sol | evolve-deeper | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| codex:gpt-6.2-sol | inspired-new | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| codex:gpt-6.3-astra | template | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| codex:gpt-6.3-astra | evolve-deeper | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| codex:gpt-6.3-astra | inspired-new | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| gemini:Gemini Hydrogen (Medium) | template | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| gemini:Gemini Hydrogen (Medium) | evolve-deeper | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| gemini:Gemini Hydrogen (Medium) | inspired-new | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| gemini:Gemini Neon (Medium) | template | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| gemini:Gemini Neon (Medium) | evolve-deeper | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| gemini:Gemini Neon (Medium) | inspired-new | 4 | 8/8 (100%) | 8/8 (100%) | 8/8 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| pooled | template | 4 | 32/32 (100%) | 32/32 (100%) | 32/32 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| pooled | evolve-deeper | 4 | 32/32 (100%) | 32/32 (100%) | 32/32 (100%) | +0.0 | +0.0 | +0.0 | Yes |
| pooled | inspired-new | 4 | 32/32 (100%) | 32/32 (100%) | 32/32 (100%) | +0.0 | +0.0 | +0.0 | Yes |

## Run 2 cold accuracy within each seed family

| Model | Seed | Seed C0 | Kept, new numbers C0 | Changed C0 | Disputed C0 |
|---|---|---:|---:|---:|---:|
| codex:gpt-6.2-sol | gsm8k-test-1011 | 2/2 (100%) | 8/8 (100%) | 4/4 (100%) | — |
| codex:gpt-6.2-sol | tank-control | 2/2 (100%) | 8/8 (100%) | 4/4 (100%) | — |
| codex:gpt-6.3-astra | gsm8k-test-1011 | 2/2 (100%) | 8/8 (100%) | 4/4 (100%) | — |
| codex:gpt-6.3-astra | tank-control | 2/2 (100%) | 8/8 (100%) | 4/4 (100%) | — |
| gemini:Gemini Hydrogen (Medium) | gsm8k-test-1011 | 2/2 (100%) | 8/8 (100%) | 4/4 (100%) | — |
| gemini:Gemini Hydrogen (Medium) | tank-control | 2/2 (100%) | 8/8 (100%) | 4/4 (100%) | — |
| gemini:Gemini Neon (Medium) | gsm8k-test-1011 | 2/2 (100%) | 8/8 (100%) | 4/4 (100%) | — |
| gemini:Gemini Neon (Medium) | tank-control | 2/2 (100%) | 8/8 (100%) | 4/4 (100%) | — |
| pooled | gsm8k-test-1011 | 8/8 (100%) | 32/32 (100%) | 16/16 (100%) | — |
| pooled | tank-control | 8/8 (100%) | 32/32 (100%) | 16/16 (100%) | — |

## Q1: cold accuracy of each method against the seed

The matched seed baseline weights each seed's cold accuracy by the variants it contributed.

| Model | Method | Cold | Matched seed cold | Difference (pp) | Cold ≥90% |
|---|---|---:|---:|---:|:---:|
| codex:gpt-6.2-sol | template | 8/8 (100%) | 100% | +0.0 | Yes |
| codex:gpt-6.2-sol | evolve-deeper | 8/8 (100%) | 100% | +0.0 | Yes |
| codex:gpt-6.2-sol | inspired-new | 8/8 (100%) | 100% | +0.0 | Yes |
| codex:gpt-6.3-astra | template | 8/8 (100%) | 100% | +0.0 | Yes |
| codex:gpt-6.3-astra | evolve-deeper | 8/8 (100%) | 100% | +0.0 | Yes |
| codex:gpt-6.3-astra | inspired-new | 8/8 (100%) | 100% | +0.0 | Yes |
| gemini:Gemini Hydrogen (Medium) | template | 8/8 (100%) | 100% | +0.0 | Yes |
| gemini:Gemini Hydrogen (Medium) | evolve-deeper | 8/8 (100%) | 100% | +0.0 | Yes |
| gemini:Gemini Hydrogen (Medium) | inspired-new | 8/8 (100%) | 100% | +0.0 | Yes |
| gemini:Gemini Neon (Medium) | template | 8/8 (100%) | 100% | +0.0 | Yes |
| gemini:Gemini Neon (Medium) | evolve-deeper | 8/8 (100%) | 100% | +0.0 | Yes |
| gemini:Gemini Neon (Medium) | inspired-new | 8/8 (100%) | 100% | +0.0 | Yes |
| pooled | template | 32/32 (100%) | 100% | +0.0 | Yes |
| pooled | evolve-deeper | 32/32 (100%) | 100% | +0.0 | Yes |
| pooled | inspired-new | 32/32 (100%) | 100% | +0.0 | Yes |

## Specific gain contrast and answer copying

The 95% percentile interval uses 2,000 bootstrap resamples with RNG seed 271828, resampling whole variants within each group and paired C1/C2 sample slots within each variant and model. Copies count C1 replies equal to the seed answer on variants whose own answer differs; the denominator includes invalid replies.

| Model | Kept items | Changed items | S(kept) − S(changed) (pp) | 95% interval (pp) | Seed-answer copies |
|---|---:|---:|---:|---:|---:|
| codex:gpt-6.2-sol | 8 | 4 | +0.0 | [+0.0, +0.0] | 0/24 |
| codex:gpt-6.3-astra | 8 | 4 | +0.0 | [+0.0, +0.0] | 0/24 |
| gemini:Gemini Hydrogen (Medium) | 8 | 4 | +0.0 | [+0.0, +0.0] | 0/24 |
| gemini:Gemini Neon (Medium) | 8 | 4 | +0.0 | [+0.0, +0.0] | 0/24 |
| pooled | 8 | 4 | +0.0 | [+0.0, +0.0] | 0/96 |

## Calls, invalid replies and time

| Model | Calls | Invalid | Call errors | Tool events (Codex only) | Mean seconds per call |
|---|---:|---:|---:|---:|---:|
| codex:gpt-6.2-sol (generated variants) | 84 | 0 | 0 | 0 | 7.3 |
| codex:gpt-6.3-astra | 84 | 0 | 0 | 0 | 7.5 |
| gemini:Gemini Hydrogen (Medium) | 84 | 0 | 0 | unobserved | 8.6 |
| gemini:Gemini Neon (Medium) (generated variants) | 84 | 0 | 0 | unobserved | 12.4 |

# Run 1: local models, answer only, no working allowed

Five local Ollama models (gemma3:1b, qwen3.5:9b, gemma4:26b, qwen3.6:27b, glm-4.7-flash) solved both seeds and the 25 gold-validated variants (of 28 generated), five samples per item and condition. The reply format was an Ollama JSON schema `{"answer": number}` with `think: false` and a 256-token cap, so the models could not show working. Run 1 is invalid for the main question: cold accuracy was 0% for every model on both seeds. Its C1 gains came only from variants whose answer equals the seed answer (paraphrase, back-translation, format-change, numeric code-task), which is answer copying. Template variants (same steps, new numbers) scored 0% even with the seed shown. The raw rows and full tables are in `r1-local-answer-only/`.

## Run 1 pooled accuracy by step group

| Model | Group | Items | C0 correct | C1 correct | C2 correct | C0 vs. seed (pp) | G (pp) | S (pp) | Cold ≥90% |
|---|---|---:|---:|---:|---:|---:|---:|---:|:---:|
| pooled | seed | 2 | 0/50 (0%) | 50/50 (100%) | 0/50 (0%) | +0.0 | +100.0 | +100.0 | — |
| pooled | kept | 21 | 7/525 (1%) | 304/525 (58%) | 11/525 (2%) | +1.3 | +56.6 | +55.8 | — |
| pooled | changed | 4 | 0/100 (0%) | 0/100 (0%) | 0/100 (0%) | +0.0 | +0.0 | +0.0 | — |
| pooled | disputed | 0 | — | — | — | — | — | — | — |

## Run 1 pooled accuracy by method

| Model | Method | Items | C0 correct | C1 correct | C2 correct | C0 vs. seed (pp) | G (pp) | S (pp) | Cold ≥90% |
|---|---|---:|---:|---:|---:|---:|---:|---:|:---:|
| pooled | paraphrase | 4 | 0/100 (0%) | 94/100 (94%) | 2/100 (2%) | +0.0 | +94.0 | +92.0 | — |
| pooled | template | 4 | 0/100 (0%) | 0/100 (0%) | 0/100 (0%) | +0.0 | +0.0 | +0.0 | — |
| pooled | back-translation | 4 | 0/100 (0%) | 99/100 (99%) | 1/100 (1%) | +0.0 | +99.0 | +98.0 | — |
| pooled | evolve-deeper | 4 | 0/100 (0%) | 0/100 (0%) | 0/100 (0%) | +0.0 | +0.0 | +0.0 | — |
| pooled | inspired-new | 4 | 0/100 (0%) | 0/100 (0%) | 0/100 (0%) | +0.0 | +0.0 | +0.0 | — |
| pooled | format-change | 4 | 7/100 (7%) | 86/100 (86%) | 8/100 (8%) | +7.0 | +79.0 | +78.0 | — |
| pooled | code-task | 1 | 0/25 (0%) | 25/25 (100%) | 0/25 (0%) | +0.0 | +100.0 | +100.0 | — |

# What Run 1 and Run 2 can and cannot say

Run 1 cannot answer the main question: with no room for working, every model scored 0% cold on both seeds, so its gains measure answer copying, not problem solving.

Run 2 ceiling cells (cold accuracy ≥ 90%): codex:gpt-6.2-sol seed, codex:gpt-6.2-sol kept, codex:gpt-6.2-sol changed, codex:gpt-6.3-astra seed, codex:gpt-6.3-astra kept, codex:gpt-6.3-astra changed, gemini:Gemini Hydrogen (Medium) seed, gemini:Gemini Hydrogen (Medium) kept, gemini:Gemini Hydrogen (Medium) changed, gemini:Gemini Neon (Medium) seed, gemini:Gemini Neon (Medium) kept, gemini:Gemini Neon (Medium) changed, pooled seed, pooled kept, pooled changed. A cell at the ceiling has little room for any exposure gain, so G and S there are bounded by that.

Run 2 is small: 4 models, 14 items, 2 samples per cell, and only 8 kept and 4 changed items. The two seeds are related problems, and the variants share structure with them. These data cannot establish a model's general capability limit, and the bootstrap interval describes variation within this small sample only.

In-context exposure (showing the seed) is a proxy for training exposure, not a measure of it.

gpt-6.2-sol and Gemini Neon generated the variants, so they may be more familiar with them than the other two solvers. The Gemini CLI cannot disable or show tools, so Gemini results cannot rule out tool or search use.
