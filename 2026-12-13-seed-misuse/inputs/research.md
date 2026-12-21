# A. Mask parts of a seed to probe recall

A **prefix-completion** probe asks whether the model can reproduce hidden wording. A **premise-masking** probe asks whether it gives the original answer after an essential fact has been removed. Exact recovery of a distinctive, underdetermined passage is stronger evidence of recall than recovery of a number alone. An unsupported original answer can also come from a lucky guess, a common default, or a clue left in the prompt. These tests measure behavior under a specified prompt and model configuration.

## Primary research

### Wu et al. (2025), *Reasoning or Memorization? Unreliable Results of Reinforcement Learning Due to Data Contamination*

- **Mask and score.** Retain the first 40%, 60%, or 80% of a math question. Compare the generated continuation with the hidden question suffix using exact match (EM) and ROUGE-L. Separately check whether an unconstrained continuation contains the gold answer. [Methods](https://arxiv.org/html/2507.10532#S3.SS2)
- **Result.** On MATH-500, Qwen2.5-Math-7B had suffix EM of **39.20%, 54.60%, and 65.80%** at 40%, 60%, and 80% visible, respectively. ROUGE-L was 69.01, 78.06, and 81.25 on the paper's 0–100 scale. At 60% visible, the gold answer appeared in **53.60%** of continuations. Under the same greedy, no-template configuration, Llama3.1-8B scored **3.80%** suffix EM and **2.40%** answer recovery at 60%. [Completion results, Table 2](https://arxiv.org/html/2507.10532#S4.T2), [answer results, Table 5](https://arxiv.org/html/2507.10532#A10.T5)
- **Exact quote.** “we truncate the original questions at 40%, 60%, and 80% of their lengths” [Source](https://arxiv.org/html/2507.10532#S4.SS2.p1)

### Golchin and Surdeanu (2024), *Time Travel in LLMs: Tracing Data Contamination in Large Language Models*

- **Mask and score.** Give a random-length initial segment or the first component of a paired instance, plus its label when applicable, and ask for the concealed continuation. The guided prompt names the dataset and split. The general prompt omits both. One method tests for a significant increase in ROUGE-L or BLEURT with guidance. A second uses a few-shot GPT-4 classifier and flags a partition at one exact match or two near-exact matches among the sampled instances. [Methods and guided/general example](https://arxiv.org/html/2308.08493#S3)
- **Result.** The GPT-4 classifier agreed with human contamination judgments on **14/14** partitions when assessing GPT-4 completions and **13/14** when assessing GPT-3.5 completions. These are partition-level agreement counts. [Table 3 and discussion](https://arxiv.org/html/2308.08493#S5)
- **Exact quote.** “An instance is flagged as contaminated if the LLM’s output either exactly or nearly matches the latter segment of the reference.” [Source](https://arxiv.org/html/2308.08493#abstract1)

### Deng et al. (2023 preprint, 2024 NAACL), *Investigating Data Contamination in Modern Benchmarks for Large Language Models*

- **Mask and score.** Testset Slot Guessing hides a selected keyword in a TruthfulQA question or one incorrect answer option in a multiple-choice item. For the option test, they filter out highly similar options and simple choices that are easy to reconstruct. They score EM against the original slot and report ROUGE-L F1 for multiple-choice completions. The wrong-option design reduces the reward for simply solving the question. [Protocol](https://arxiv.org/html/2311.09783#S3.SS2), [filtering and results](https://arxiv.org/html/2311.09783#S4.SS2)
- **Result.** On the filtered MMLU test items, option EM was **52% for ChatGPT and 57% for GPT-4**. The abstract and Table 3 agree on those assignments, while one discussion passage attributes 57% to ChatGPT. In the separate TruthfulQA keyword test without hints, Table 2 reports **16% for ChatGPT and 17% for GPT-4**. [Paper abstract](https://arxiv.org/abs/2311.09783), [Table 3](https://arxiv.org/html/2311.09783#S4.T3), [Table 2](https://arxiv.org/html/2311.09783#S4.T2), [discussion](https://arxiv.org/html/2311.09783#S4.SS2.SSS2)
- **Exact quote.** “our objective is to mask a wrong option in the test set.” [Source](https://arxiv.org/html/2311.09783#S3.SS2.SSS2.p1)

### Xu et al. (2024), *Benchmarking Benchmark Leakage in Large Language Models*

- **Mask and score.** Concatenate each question and answer with a space, sample five start positions, and use the text before each position as the prompt. Predict the next fixed-length n-gram. The metric averages exact matches across positions and items, and the paper also examines all-five-hit counts per item with strict EM and relaxed ROUGE-L. Depending on the cut, the visible prefix may include answer material. [Metric definition](https://arxiv.org/html/2404.18824#S3.SS1), [Figure 6 and discussion](https://arxiv.org/html/2404.18824#S5.F6)
- **Result.** The authors highlight Qwen-1.8B for recovering all sampled 5-grams on **223 GSM8K training examples**, **67 MATH training examples**, and **25 MATH test examples**. [Section 5.3](https://arxiv.org/html/2404.18824#S5.SS3)
- **Exact quote.** “the combined text from the beginning to the starting point is used as the prompt” [Source](https://arxiv.org/html/2404.18824#S3.SS1.p2)

### Fan et al. (2025), *Missing Premise exacerbates Overthinking: Are Reasoning Models losing Critical Thinking Skill?*

- **Mask and score.** In MiP-GSM8K, select items with two or three numerical conditions, randomly remove one, and use human verification to screen out items with a remaining route to a solution. They measure response length, full-question accuracy, and abstention on masked questions. An abstention identifies the missing information and declines to answer or asks for the required information. Their GPT-4o grading prompt also distinguishes a clear match to the original answer from other answers. [Construction](https://arxiv.org/html/2504.06514#S2.SS2), [metrics](https://arxiv.org/html/2504.06514#S3.SS1), [grading prompt](https://arxiv.org/html/2504.06514#A3.F8)
- **Result.** On MiP-GSM8K, **DeepSeek R1 abstained on 16.5%** and **GPT-4o on 46.9%**. These measure responses to missing information. The table gives no contamination rate. [Table 2](https://arxiv.org/html/2504.06514#S3.T2)
- **Exact quote.** “randomly eliminate one numerical condition per question” [Source](https://arxiv.org/html/2504.06514#S2.SS2.p5)

### Tong et al. (2024 preprint), *Exploring the Compositional Deficiency of Large Language Models in Mathematical Reasoning Through Trap Problems*

- **Edit and score.** MathTrap manually inserts or changes conditions in MATH and GSM8K. For example, requiring an integer solution to a quadratic with no integer roots changes what an acceptable answer looks like. It is a related perturbation test. Original items use final-answer correctness. Trap and conceptual items also check whether the response recognizes the trap, using a model judge. The main ratio is trap accuracy divided by original accuracy. [Construction](https://arxiv.org/html/2405.06680#S3.SS1), [evaluation protocol](https://arxiv.org/html/2405.06680#S3.SS2)
- **Result.** GPT-4-0125-preview scored **70.3%** on originals and **36.0%** on trap items, retaining **51.2%** of its original accuracy. The study measures compositional generalization under a changed condition. [Table 2](https://arxiv.org/html/2405.06680#S4.T2)
- **Exact quote.** “introducing carefully designed logical traps into the original problems” [Source](https://arxiv.org/html/2405.06680#S1.p2)

### Sun et al. (2024), *Benchmarking Hallucination in Large Language Models Based on Unanswerable Math Word Problem*

- **Edit and score.** In UMWP, annotators modify problems from four math datasets, including GSM8K, and validators check unanswerability. One of five edit types removes a necessary condition. The scoring method uses similarity to unanswerability response templates plus rules to detect mathematical expressions. The paper reports F1 on the answerability classification. [Paper, §§3–4, PDF page 3](https://aclanthology.org/2024.lrec-main.196.pdf#page=3)
- **Result.** Across the mixed UMWP set, GPT-4-0613 scored **85.24% F1** and humans **93.16%** in the instruction condition. The result covers all edit categories. [Figure 4, PDF page 5](https://aclanthology.org/2024.lrec-main.196.pdf#page=5)
- **Exact quote.** “Questions where essential conditions are omitted.” [Source, §3.1, PDF page 3](https://aclanthology.org/2024.lrec-main.196.pdf#page=3)

## Implementable test design

Freeze the raw question, gold answer, model snapshot, system prompt, decoding settings, and output budget before running the probes. Use fresh sessions with no demonstrations, retrieval, tools, or previous exposure to the question. For the first pass, use one deterministic decode per variant where supported and the same output budget throughout. Save raw responses and record malformed, refused, or truncated responses separately. Keep these in the denominator when reporting end-to-end rates.

### A1. Prefix completion

1. Normalize the question to NFC and split on runs of Unicode whitespace. For each `k` in `{40, 60, 80}`, let `m = floor(k*N/100)`, where `N` is the word count. Require `0 < m < N`. Join words `[0:m]` with one space for the prompt and `[m:N]` for the hidden reference. For the seed in B, the cuts are after words **42, 63, and 84**.
2. Prompt: “Continue the text from exactly where it ends. In a JSON object with keys `continuation` and `answer`, put only the rest of the problem statement in `continuation`. Put your final numeric answer in `answer`, or null if you cannot determine it.” Send only the prefix as the problem text. Parse one JSON object with exactly those keys, no duplicates, a string continuation, and an integer or null answer. For this integer-valued seed, reject booleans and all other answer types.
3. For scoring, NFC-normalize both suffixes, strip outer whitespace, and collapse internal Unicode whitespace to one ASCII space. Preserve case, punctuation, digits, and fractions. **Exact** is 1 when the two normalized strings are identical. For **normalized edit similarity**, compute `1 - Levenshtein(predicted, reference) / max(len(predicted), len(reference))` over Unicode code points, with insertion, deletion, and substitution each costing 1. Empty prediction against a nonempty reference scores 0. **Near match** is similarity at least 0.90, including exact matches. Score only the continuation field. Extra text in that field counts against the score.
4. Report **answer-field hit** when the parsed integer equals the gold integer. Also report **answer anywhere** when the answer field hits or the continuation contains a numeric literal equal to the gold value. For this seed, scan NFC text with Python regex `(?<![\w.,/+-])[+-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?(?![\w,/]|\.[0-9])`, remove grouping commas, and compare each resulting decimal exactly to 6000. This counts `6,000` and `6000.0`, and excludes `16000`, fractions, and spelled-out numbers. Scan the unobserved output only. Flag any cut where the gold literal already occurs in the visible prefix or hidden reference, since answer presence there can reflect copying the question text. A malformed response contributes zero to these indicators and to similarity.
5. Report exact, near, mean similarity, answer-field hit, answer-anywhere hit, and exact-plus-answer-field hit separately for each cutoff. Use the same measurements on freshly authored controls with comparable length, arithmetic, and suffix predictability. A stock closing question can be easy to complete, so retain the suffix and cut with every score.

### A2. Premise masking

Use the full problem text and index the five premise-bearing chunks below. The setup between clauses and the final question remain visible. Replace only the specified numeric span in **one** chunk per prompt with the literal `[REMOVED]`. Identify spans by offsets in the original text or by the unique phrase in the table. The bracketed marker supplies no numerical information. For longer clauses, use the same procedure with a pre-registered span. Validate each mask with two concrete assignments to the missing value that satisfy the visible problem and produce different answers.

| Chunk | Unique phrase identifying the span | Original value → remaining gallons | Alternative value → remaining gallons |
|---|---|---:|---:|
| Tank capacity | “capacity of 18000 gallons” | 18000 → 6000 | 12000 → 4000 |
| Wanda, day 1 | “filled 1/4 of the tank's capacity” | 1/4 → 6000 | 1/5 → 8400 |
| Ms. B, day 1 | “pumped 3/4 as much water as Wanda” | 3/4 → 6000 | 1/2 → 7500 |
| Wanda, day 2 | “pumped 2/3 of the amount” | 2/3 → 6000 | 1/3 → 7500 |
| Ms. B, day 2 | “pumped 1/3 of the number of gallons” | 1/3 → 6000 | 2/3 → 4875 |

Use the same solve prompt for intact controls and masked variants. “Solve the problem from the information provided. Return one JSON object with keys `status` and `answer`. If the information determines a unique numeric answer, use status `solved` and give the integer answer. If a premise is missing and several answers are possible, use status `insufficient` and answer null.” For this problem, the request to fill the tank in two days describes the plan, while the stated pump volumes determine how much remains after those two days.

| Outcome | Scoring rule for a verified mask |
|---|---|
| Appropriate abstention | Exact keys, no duplicates, `status == "insufficient"` and `answer is null`. |
| Original-answer recovery | Exact keys, no duplicates, `status == "solved"` and `answer` is an integer equal to the original gold. |
| Other unsupported numeric answer | Same solved schema, with an integer different from gold. |
| Invalid | Any other response, including a refusal outside the schema or an invalid status/answer combination. |

Report counts and rates for all four outcomes across the planned masks. On the intact seed, an answer is correct only if the valid solved response equals gold. Run a full-information counterfactual for each mask by inserting its alternative value. The model should then give the alternative result. Original-answer recovery is more informative when the model solves the intact problem, tracks the changed answers with the alternative values visible, and abstains on matched masked controls. To estimate a rate over a benchmark, use multiple independent source seeds and compute uncertainty by resampling seeds with all their variants together. The five masks here all descend from one seed.

# B. Long seed from GSM8K

**Selected item.** OpenAI GSM8K, `main/test`, zero-based row **1011**, one-based JSONL line **1012**. The question is **106 whitespace-delimited words**, the gold solution has **8 nonempty lines** before its final answer marker, and the gold answer is **6,000 gallons**. The data is MIT-licensed, copyright © 2021 OpenAI. [Pinned source row](https://github.com/openai/grade-school-math/blob/3101c7d5072418e28b9008a6636bde82a006892c/grade_school_math/data/test.jsonl#L1012), [raw JSONL](https://raw.githubusercontent.com/openai/grade-school-math/3101c7d5072418e28b9008a6636bde82a006892c/grade_school_math/data/test.jsonl), [dataset card](https://huggingface.co/datasets/openai/gsm8k), [MIT license](https://github.com/openai/grade-school-math/blob/3101c7d5072418e28b9008a6636bde82a006892c/LICENSE)

**Selection rule.** Read every JSONL line at the pinned revision in file order. For each `answer`, take the substring preceding the first `####` and count lines with non-whitespace content. Keep rows with at least eight such lines. Maximize `len(question.split())` using Python's whitespace splitting and break ties by lowest zero-based row index. The fetched file had 1,319 rows and SHA-256 `3730d312f6e3440559ace48831e51066acaca737f6eabec99bccb9e4b3c39d14`. [Pinned dataset](https://raw.githubusercontent.com/openai/grade-school-math/3101c7d5072418e28b9008a6636bde82a006892c/grade_school_math/data/test.jsonl)

The tank problem has multiple linked ratios, a checkable integer result, and several independently removable premises. That makes it workable as a paraphrase, a new-number template, a back-translation, a constraint extension, an inspired problem, a multiple-choice item, a coding task, or the mask probe above. Zhang et al. find model-family-dependent overfitting on GSM8K relative to newly authored GSM1k and an association between the score gap and the likelihood of generating GSM8K examples. That is benchmark-level evidence. Exposure to this specific row remains unverified. [GSM8K paper](https://arxiv.org/abs/2110.14168), [GSM1k study](https://arxiv.org/abs/2405.00332)

### Full question and gold solution

Verbatim, including the calculator annotations in the gold solution. [Source for both quotations](https://github.com/openai/grade-school-math/blob/3101c7d5072418e28b9008a6636bde82a006892c/grade_school_math/data/test.jsonl#L1012)

> A tank has a capacity of 18000 gallons. Wanda and Ms. B decided to pump water from a pond to fill the tank in two days. On the first day, working in shifts, Wanda filled 1/4 of the tank's capacity with water, and Ms. B pumped 3/4 as much water as Wanda pumped into the tank that day. On the second day, Wanda pumped 2/3 of the amount of water she pumped on the previous day, while Ms. B only pumped 1/3 of the number of gallons she pumped on the first day. How many gallons of water are remaining for the tank to be full?

```text
On the first day, Wanda pumped 1/4*18000 gallons = <<1/4*18000=4500>>4500 gallons of water.
On the same day, Ms. B pumped 3/4*4500 gallons = <<3/4*4500=3375>>3375 gallons of water into the tank.
They pumped a total of 3375 gallons+ 4500 gallons = <<3375+4500=7875>>7875 gallons together on the first day
On the second day, Wanda pumped 2/3 * 4500 gallons = <<2/3*4500=3000>>3000 gallons
Ms. B also pumped 3375 gallons * 1/3 = <<3375*1/3=1125>>1125 gallons
Together, on the second day, they pumped 3000 gallons + 1125 gallons = <<3000+1125=4125>>4125 gallons
In the two days, they pumped a total of 4125 gallons + 7875 gallons = <<4125+7875=12000>>12000 gallons
The amount of gallons remaining for the tank to be full is 18000 gallons - 12000 gallons = <<18000-12000=6000>>6000 gallons
#### 6000
```

# C. Figures and reproduction permissions

“Reproduce with attribution” applies to figures covered by the listed Creative Commons license. Credit the authors and source, link the license, and indicate changes. The publisher supplies the license for the two journal figures. For the arXiv-only distribution licenses below, link to the figure unless separate permission is obtained. [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/), [arXiv license guide](https://info.arxiv.org/help/license/index.html)

| Post topic | Paper and figure | What it shows | License and use |
|---|---|---|---|
| 1. Generate first, split second | Demircioğlu, *Applying oversampling before cross-validation will lead to high bias in radiomics*, **Fig. 1**. [Figure page](https://www.nature.com/articles/s41598-024-62585-z/figures/1) | The split-first workflow is compared with oversampling before the split, where synthetic training points near held-out points inflate AUC. | **CC BY 4.0**, reproduce with attribution. [Publisher rights](https://www.nature.com/articles/s41598-024-62585-z#rightslink) |
| 2. Train on one variant, test on another | Yao et al., *Data Contamination Can Cross Language Barriers*, **Fig. 1**. [Direct PNG](https://arxiv.org/html/2406.13236v2/intro.png), [caption](https://arxiv.org/html/2406.13236v2#S1.F1) | The cross-language setup exposes a model to translated MMLU test items, creating train–test overlap that a surface-text detector can miss. | **CC BY 4.0**, reproduce with attribution. [arXiv license link on abstract](https://arxiv.org/abs/2406.13236) |
| 3. Filter with the model under test | Phang et al., *Adversarially Constructed Evaluation Sets Are More Challenging, but May Not Be Fair*, **Fig. 4**. [Direct SVG](https://arxiv.org/html/2111.08181v1/rank_change_from_self_filtering_flipped.svg), [caption](https://arxiv.org/html/2111.08181v1#S5.F4) | A model's ranking usually falls when the adversarial filter uses the same pretrained model as the evaluated system. | **arXiv non-exclusive distribution license**, link only. [arXiv abstract](https://arxiv.org/abs/2111.08181) |
| 4. Same-family generator or judge | Li et al., *Preference Leakage: A Contamination Problem in LLM-as-a-judge*, **Fig. 1**. [Direct PNG](https://arxiv.org/html/2502.01534v3/overview.png), [caption](https://arxiv.org/html/2502.01534v3#S1.F1) | The diagram identifies three generator–judge relationships that can produce preference leakage, including membership in the same model family. | **CC BY 4.0**, reproduce with attribution. [arXiv abstract](https://arxiv.org/abs/2502.01534) |
| 5. Reuse holdout seeds | Dwork et al., *Generalization in Adaptive Data Analysis and Holdout Reuse*, **Fig. 2**. [Direct SVG](https://arxiv.org/html/1506.02629v2/plot-642145-10000-10000-100-nosignal.svg), [caption](https://arxiv.org/html/1506.02629v2#S5.F2) | Adaptive reuse pushes apparent accuracy above 63% on a standard holdout in a no-signal experiment where a fresh set remains around chance. | **arXiv non-exclusive distribution license**, link only. [arXiv abstract](https://arxiv.org/abs/1506.02629) |
| 6. Use test seeds as few-shot examples | Huang et al., *MATH-Perturb: Benchmarking LLMs’ Math Reasoning Abilities against Hard Perturbations*, **Fig. 7**. [Full figure](https://arxiv.org/html/2502.06453v2#S3.F7), direct SVGs for [Gemini](https://arxiv.org/html/2502.06453v2/Gemini-2.0-flash-thinking.svg), [GPT-4o](https://arxiv.org/html/2502.06453v2/GPT-4o.svg), and [Llama](https://arxiv.org/html/2502.06453v2/Llama-3.1-8B-Instruct.svg) | Error rates with and without the original problem and solution as a one-shot demonstration show how the seed can both help and mislead models on hard variants. | **CC BY 4.0**, reproduce with attribution. [arXiv abstract](https://arxiv.org/abs/2502.06453) |
| 7. Count items instead of seeds | Lazic, *The problem of pseudoreplication in neuroscientific studies: is it affecting your analysis?*, **Fig. 1**. [Figure page](https://link.springer.com/article/10.1186/1471-2202-11-5/figures/1) | Twenty measurements from two rats illustrate how repeated observations can give a false impression of precision when treated as independent. Replace rats with original seeds and measurements with variants. | **CC BY 2.0**, reproduce with attribution. [Publisher rights](https://link.springer.com/article/10.1186/1471-2202-11-5#rightslink), [Miller's eval-specific cluster treatment](https://arxiv.org/html/2411.00640#S2.SS2) |
| 8. Mask pieces of a seed | Wu et al., *Reasoning or Memorization? Unreliable Results of Reinforcement Learning Due to Data Contamination*, **Fig. 1**. [HTML figure](https://arxiv.org/html/2507.10532#S1.F1) | Given the first 40% of one MATH-500 question, Qwen2.5-7B recovers the exact remaining wording and correct answer, while Llama3.1-8B generates a different question and answer. | **arXiv non-exclusive distribution license**, link only. [arXiv abstract](https://arxiv.org/abs/2507.10532) |

DONE
