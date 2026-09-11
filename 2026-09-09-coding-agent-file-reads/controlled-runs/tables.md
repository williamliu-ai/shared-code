# Aggregate results

| question | run | model | wall s | tool calls | reads | targeted | whole >350 | read bytes | files read | uncached input | cached input | output | cost USD | answer correct? |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Q1 | CC#1 | claude-opus-5[1m] | 26.58 | 4 | 1 | 1 | 0 | 6519 | 1 | 39520 | 189508 | 1548 | 0.5286 | yes |
| Q1 | CC#2 | claude-fable-5-1 | 18.43 | 1 | 1 | 0 | 1 | 58087 | 1 | 53308 | 49962 | 913 | 1.1240 | yes |
| Q1 | Codex#1 | gpt-5.3-codex-spark | 9.19 | 2 | 2 | 2 | 0 | 32907 | 1 | 34023 | 23296 | 2820 | — | yes |
| Q1 | Codex#2 | gpt-5.3-codex-spark | 7.79 | 2 | 2 | 2 | 0 | 32907 | 1 | 33518 | 23424 | 2672 | — | yes |
| Q2 | CC#1 | claude-fable-5-1 | 20.25 | 4 | 3 | 3 | 0 | 8839 | 1 | 36643 | 99106 | 1279 | 0.8209 | yes, 12/12 |
| Q2 | CC#2 | claude-fable-5-1 | 24.97 | 2 | 1 | 1 | 0 | 20886 | 1 | 16127 | 125259 | 1565 | 0.4314 | yes, 12/12 |
| Q2 | Codex#1 | gpt-5.3-codex-spark | 7.87 | 2 | 1 | 0 | 1 | 40214 | 1 | 17162 | 54912 | 2875 | — | incomplete, 6/12 |
| Q2 | Codex#2 | gpt-5.3-codex-spark | 17.21 | 9 | 3 | 3 | 0 | 45436 | 1 | 34570 | 252800 | 4690 | — | incomplete, 6/12 |
| Q3 | CC#1 | claude-fable-5-1 | 18.62 | 2 | 2 | 0 | 0 | 27868 | 2 | 37982 | 53518 | 1131 | 0.8292 | yes |
| Q3 | CC#2 | claude-fable-5-1 | 20.85 | 2 | 2 | 0 | 0 | 27868 | 2 | 11740 | 79764 | 1262 | 0.3175 | yes |
| Q3 | Codex#1 | gpt-5.3-codex-spark | 8.49 | 1 | 1 | 0 | 0 | 26789 | 2 | 17424 | 18304 | 1136 | — | partial |
| Q3 | Codex#2 | gpt-5.3-codex-spark | 11.20 | 2 | 2 | 2 | 0 | 26894 | 2 | 17463 | 18432 | 1780 | — | partial |
