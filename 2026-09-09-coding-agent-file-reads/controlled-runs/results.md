# Claude Code and Codex CLI: file-read behaviour on three read-heavy questions

T is the start of the first controlled run. Each question was run twice with each tool, sequentially; all twelve runs exited successfully on the first attempt.

The controlled repository is described only as **the test repository**. The exact source tree, raw transcripts, answers, standard error, and commands are not published. The checked-in aggregates are sufficient to reproduce the tables and check the article's controlled-run claim.

## Method

- Three source-reading questions: identify targeted-read classification, enumerate tests for JavaScript command batches, and explain a read-profile table.
- Two runs per question per tool, with wall time measured around each harness invocation.
- The profiler classified native and shell file reads; searches were not counted as reads.
- Correctness was manually checked against the test repository. Claude Code was complete on all six answers. Codex was complete on the two classification answers, incomplete on both batch-test answers, and partial on both table-definition answers. On the batch-test question the ground truth was 12 methods: both Claude Code runs listed 12 of 12; both Codex runs listed the same 6 of 12, after Codex's own output cap truncated its whole-file read to 491 lines in the first run.
- Token counters are harness counters. Claude Code's published cost is its harness list-price figure; Codex reported no cost.

## Findings

Claude Code completed 6/6 responses; Codex completed 2/6. Codex was roughly twice as fast on these small runs. Codex used slices in 9 of 11 reads, while Claude Code mixed slices, searches, and whole reads. Each tool had one whole read over 350 lines. These are observations from two runs per prompt, not a benchmark.

See [tables.md](tables.md) for the aggregate measurements. `rows.json` contains only the fields represented there.
