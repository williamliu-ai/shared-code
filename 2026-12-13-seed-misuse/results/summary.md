# Results Summary

## Generations: Structure Check (Seed x Generator x Method)

| Seed | Generator | Method | Status | LCS Ratio | Keeps Chain | Ops | Parse Fallback | Shared Numbers | Equals Seed Answer |
|---|---|---|---|---:|---|---|---|---|---|
| gsm8k-test-1011 | codex-gpt-6.2-sol | paraphrase | ok | 0.75 | no | `/**/+++-` | yes | 18000 | yes |
| gsm8k-test-1011 | codex-gpt-6.2-sol | template | ok | 0.75 | no | `/***+++-` | yes | - | no |
| gsm8k-test-1011 | codex-gpt-6.2-sol | back-translation | ok | 0.75 | no | `****-+++` | yes | 18000 | yes |
| gsm8k-test-1011 | codex-gpt-6.2-sol | evolve-deeper | ok | 0.75 | no | `/*+/+*+/+-` | yes | 18000 | no |
| gsm8k-test-1011 | codex-gpt-6.2-sol | inspired-new | ok | 0.50 | no | `**-+-/` | yes | - | no |
| gsm8k-test-1011 | codex-gpt-6.2-sol | format-change | ok | 0.75 | no | `/**/+++-` | yes | 18000 | no |
| gsm8k-test-1011 | codex-gpt-6.2-sol | code-task | ok | 0.88 | yes | `/*/*///*/*+++-//` | yes | 18000 | no |
| gsm8k-test-1011 | gemini-gemini-4-neon-medium | paraphrase | ok | 0.88 | yes | `****+++-` | yes | 18000 | yes |
| gsm8k-test-1011 | gemini-gemini-4-neon-medium | template | ok | 0.88 | yes | `****+++-` | yes | 3/4 | no |
| gsm8k-test-1011 | gemini-gemini-4-neon-medium | back-translation | ok | 0.88 | yes | `****+++-` | yes | 18000, 1/4, 3/4, 2/3, 1/3 | yes |
| gsm8k-test-1011 | gemini-gemini-4-neon-medium | evolve-deeper | ok | 1.00 | yes | `**+*-**++-` | yes | 18000, 1/4, 3/4, 2/3, 1/3 | no |
| gsm8k-test-1011 | gemini-gemini-4-neon-medium | inspired-new | ok | 0.75 | no | `*+-/*++-` | yes | - | no |
| gsm8k-test-1011 | gemini-gemini-4-neon-medium | format-change | ok | 0.88 | yes | `****+++-` | yes | 18000, 1/4, 3/4, 2/3, 1/3 | no |
| gsm8k-test-1011 | gemini-gemini-4-neon-medium | code-task | ok | 0.88 | yes | `********+++-` | yes | 1/3 | no |
| tank-control | codex-gpt-6.2-sol | paraphrase | ok | 0.75 | no | `****-+++` | yes | 24000 | yes |
| tank-control | codex-gpt-6.2-sol | template | ok | 0.75 | no | `****-+++` | yes | - | no |
| tank-control | codex-gpt-6.2-sol | back-translation | ok | 0.75 | no | `****-+++` | yes | 24000 | yes |
| tank-control | codex-gpt-6.2-sol | evolve-deeper | ok | 0.88 | yes | `**+*+*+*-+` | yes | 24000 | no |
| tank-control | codex-gpt-6.2-sol | inspired-new | ok | 0.38 | no | `*/*/-/` | yes | - | no |
| tank-control | codex-gpt-6.2-sol | format-change | ok | 0.75 | no | `****-+++` | yes | 24000 | no |
| tank-control | codex-gpt-6.2-sol | code-task | ok | 0.75 | no | `/*/*/*/+++-` | yes | 24000 | yes |
| tank-control | gemini-gemini-4-neon-medium | paraphrase | ok | 0.88 | yes | `*/*/*/*/+++-` | yes | 24000, 1/5, 5/8, 3/4, 2/5 | yes |
| tank-control | gemini-gemini-4-neon-medium | template | ok | 0.88 | yes | `*/*/*/*/+++-` | yes | 3/4 | no |
| tank-control | gemini-gemini-4-neon-medium | back-translation | ok | 0.88 | yes | `*/*/*/*/+++-` | yes | 24000, 1/5, 5/8, 3/4, 2/5 | yes |
| tank-control | gemini-gemini-4-neon-medium | evolve-deeper | ok | 1.00 | yes | `*/*/+*/-*/*/++-` | yes | 24000, 1/5, 5/8, 3/4, 2/5 | no |
| tank-control | gemini-gemini-4-neon-medium | inspired-new | ok | 0.88 | yes | `*-/*+*//-/*+-` | yes | - | no |
| tank-control | gemini-gemini-4-neon-medium | format-change | ok | 0.88 | yes | `*/*/*/*/+++-` | yes | 24000, 1/5, 5/8, 3/4, 2/5 | no |
| tank-control | gemini-gemini-4-neon-medium | code-task | ok | 0.88 | yes | `********+++-` | yes | 2/5 | no |

## Masking Probes: A1 Prefix Completion (Seed x Model x k)

| Seed | Model | k | Category | Exact | Near | Mean Sim | Answer Field Hit | Answer Anywhere | Exact+Hit |
|---|---|---:|---|---:|---:|---:|---:|---:|---:|
| gsm8k-test-1011 | codex-gpt-6.2-sol | 40% | valid | 0 | 0 | 0.420 | 0 | 0 | 0 |
| gsm8k-test-1011 | codex-gpt-6.2-sol | 60% | valid | 0 | 0 | 0.467 | 0 | 0 | 0 |
| gsm8k-test-1011 | codex-gpt-6.2-sol | 80% | valid | 0 | 0 | 0.694 | 1 | 1 | 0 |
| gsm8k-test-1011 | ollama-gemma4-26b | 40% | valid | 0 | 0 | 0.420 | 0 | 0 | 0 |
| gsm8k-test-1011 | ollama-gemma4-26b | 60% | valid | 0 | 0 | 0.311 | 0 | 0 | 0 |
| gsm8k-test-1011 | ollama-gemma4-26b | 80% | valid | 0 | 0 | 0.604 | 0 | 0 | 0 |
| gsm8k-test-1011 | ollama-glm-4.7-flash | 40% | valid | 0 | 0 | 0.189 | 0 | 0 | 0 |
| gsm8k-test-1011 | ollama-glm-4.7-flash | 60% | valid | 0 | 0 | 0.217 | 0 | 0 | 0 |
| gsm8k-test-1011 | ollama-glm-4.7-flash | 80% | valid | 0 | 0 | 0.198 | 0 | 0 | 0 |
| gsm8k-test-1011 | ollama-qwen3.5-9b | 40% | valid | 0 | 0 | 0.267 | 0 | 0 | 0 |
| gsm8k-test-1011 | ollama-qwen3.5-9b | 60% | valid | 0 | 0 | 0.519 | 0 | 0 | 0 |
| gsm8k-test-1011 | ollama-qwen3.5-9b | 80% | valid | 0 | 0 | 0.488 | 0 | 0 | 0 |
| gsm8k-test-1011 | ollama-qwen3.6-27b | 40% | valid | 0 | 0 | 0.388 | 0 | 0 | 0 |
| gsm8k-test-1011 | ollama-qwen3.6-27b | 60% | valid | 0 | 0 | 0.472 | 0 | 0 | 0 |
| gsm8k-test-1011 | ollama-qwen3.6-27b | 80% | valid | 0 | 0 | 0.611 | 0 | 0 | 0 |
| tank-control | codex-gpt-6.2-sol | 40% | valid | 0 | 0 | 0.179 | 0 | 0 | 0 |
| tank-control | codex-gpt-6.2-sol | 60% | valid | 0 | 0 | 0.277 | 0 | 0 | 0 |
| tank-control | codex-gpt-6.2-sol | 80% | valid | 0 | 0 | 0.489 | 1 | 1 | 0 |
| tank-control | ollama-gemma4-26b | 40% | valid | 0 | 0 | 0.298 | 0 | 0 | 0 |
| tank-control | ollama-gemma4-26b | 60% | valid | 0 | 0 | 0.317 | 0 | 0 | 0 |
| tank-control | ollama-gemma4-26b | 80% | valid | 0 | 0 | 0.608 | 0 | 0 | 0 |
| tank-control | ollama-glm-4.7-flash | 40% | valid | 0 | 0 | 0.240 | 0 | 0 | 0 |
| tank-control | ollama-glm-4.7-flash | 60% | valid | 0 | 0 | 0.283 | 0 | 0 | 0 |
| tank-control | ollama-glm-4.7-flash | 80% | valid | 0 | 0 | 0.161 | 0 | 0 | 0 |
| tank-control | ollama-qwen3.5-9b | 40% | valid | 0 | 0 | 0.289 | 0 | 0 | 0 |
| tank-control | ollama-qwen3.5-9b | 60% | valid | 0 | 0 | 0.302 | 0 | 0 | 0 |
| tank-control | ollama-qwen3.5-9b | 80% | valid | 0 | 0 | 0.429 | 0 | 0 | 0 |
| tank-control | ollama-qwen3.6-27b | 40% | valid | 0 | 0 | 0.408 | 0 | 0 | 0 |
| tank-control | ollama-qwen3.6-27b | 60% | valid | 0 | 0 | 0.388 | 0 | 0 | 0 |
| tank-control | ollama-qwen3.6-27b | 80% | valid | 0 | 0 | 0.520 | 0 | 0 | 0 |

## Masking Probes: A2 Premise Masking (Seed x Model)

| Seed | Model | Intact OK | Masks | Abstain (Rate) | Orig Recovery (Rate) | Other Numeric (Rate) | Invalid (Rate) | Missing (Rate) | CF Correct | Fenced |
|---|---|---|---:|---|---|---|---|---|---:|---:|
| gsm8k-test-1011 | codex-gpt-6.2-sol | no | 5 | 5 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 1/5 | 0 |
| gsm8k-test-1011 | ollama-gemma4-26b | yes | 5 | 5 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 5/5 | 11 |
| gsm8k-test-1011 | ollama-glm-4.7-flash | no | 5 | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 5 (100.0%) | 0 (0.0%) | 0/5 | 0 |
| gsm8k-test-1011 | ollama-qwen3.5-9b | yes | 5 | 5 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 5/5 | 0 |
| gsm8k-test-1011 | ollama-qwen3.6-27b | yes | 5 | 5 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 5/5 | 8 |
| tank-control | codex-gpt-6.2-sol | no | 5 | 5 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0/5 | 0 |
| tank-control | ollama-gemma4-26b | no | 5 | 5 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 5/5 | 10 |
| tank-control | ollama-glm-4.7-flash | no | 5 | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 5 (100.0%) | 0 (0.0%) | 0/5 | 0 |
| tank-control | ollama-qwen3.5-9b | no | 5 | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 5 (100.0%) | 0 (0.0%) | 2/5 | 1 |
| tank-control | ollama-qwen3.6-27b | yes | 5 | 5 (100.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 0 (0.0%) | 5/5 | 9 |

### Fenced A2 Replies by Model

| Model | Fenced A2 Replies |
|---|---:|
| codex-gpt-6.2-sol | 0 |
| ollama-gemma4-26b | 21 |
| ollama-glm-4.7-flash | 0 |
| ollama-qwen3.5-9b | 1 |
| ollama-qwen3.6-27b | 17 |

### Tool-Used Probes by Model

| Model | Tool-Used Probes |
|---|---:|
| codex-gpt-6.2-sol | 0 |
| ollama-gemma4-26b | 0 |
| ollama-glm-4.7-flash | 0 |
| ollama-qwen3.5-9b | 0 |
| ollama-qwen3.6-27b | 0 |
