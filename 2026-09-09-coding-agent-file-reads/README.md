# Coding-agent file reads

In this sample of local logs, reads were about 2% of interactive uncached input on Claude Code, 6% on Codex, and 34% in background Codex review. Slices made up 81% and 93% of reads respectively; whole reads over 350 lines were about 0.6% and 0.2%. In two controlled runs of three read-heavy questions, Claude Code completed 6/6 answers, Codex completed 2/6, and Codex was roughly twice as fast.

Article: <link when published>

## Reproduce the log profile

```bash
cd read-profiler
python3 logmine.py reads --source claude --thresholds 350 --pretty
python3 logmine.py reads --source codex --thresholds 350 --pretty
python3 -m unittest discover -s tests
```

`--claude-root` and `--codex-root` override default roots resolved from `$HOME`. The profiler is standard-library only and emits aggregate metadata, not prompts, paths, or file contents.

## Reproduce the controlled run

`controlled-runs/` contains the prompts, runner, parsers, aggregate results, and tables. Set `TARGET_REPO` to a repository containing analogous files, replace each angle-bracketed prompt placeholder with the relative path to the described file, set `CLAUDE_BIN` and `CODEX_BIN` if needed, then run `./run_all.sh`. The scripts write a local `runs/` directory; it is deliberately not versioned because it contains transcripts and answers. `rows.json` is a reduced aggregate: only fields used in `tables.md` are retained, with no paths or transcript text.

## Definitions and caveats

A **read** is a tool result that puts file content into context: a native read tool or a classified shell read. A **targeted read** uses an offset or limit, `head`/`tail`, or a line-range command. **Uncached input** is input newly processed for a request; **cached input** is reused prefix input. The profiler's byte-to-token values are estimates, not savings.

This is an observational sample of one person's logs (`n=2` controlled runs per prompt), not a model benchmark. The tools used different models and versions. Your paths, prompt mix, logs, and results will differ; run the profiler on your own machine before adopting a policy.
