# Repeated runs

The same 50 tasks, without search. Tasks repaired, as the mean over complete runs with the lowest and highest run. Levels are those of [`grading.py`](../../src/repairgym/grading.py).

| Model | Runs | Check passes | + package identity | + declared limits hold | + own package imports |
| --- | --- | --- | --- | --- | --- |
| gpt-6-luna:openai | 3 | 28.3 (28 to 29) | 28.3 (28 to 29) | 17.3 (16 to 18) | 10.7 (10 to 11) |
| claude-haiku-5-5:anthropic | 3 | 27.3 (27 to 28) | 27.3 (27 to 28) | 18.0 (18 to 18) | 11.0 (11 to 11) |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | 3 | 26.7 (26 to 27) | 26.7 (26 to 27) | 17.0 (17 to 17) | 10.0 (10 to 10) |
| MiniMaxAI/MiniMax-M3.1-Flash:modelrun | 3 | 25.0 (24 to 26) | 25.0 (24 to 26) | 16.7 (15 to 19) | 10.3 (9 to 11) |
| PrimeIntellect/INTELLECT-4:primeintellect | 3 | 23.3 (22 to 25) | 23.3 (22 to 25) | 16.7 (16 to 18) | 9.7 (9 to 11) |
| Qwen/Qwen4-35B-A3B:coreweave | 3 | 23.3 (22 to 24) | 23.3 (22 to 24) | 15.7 (15 to 16) | 8.3 (7 to 9) |
| openai/gpt-oss-120b:crusoe | 3 | 18.0 (17 to 19) | 18.0 (17 to 19) | 6.3 (5 to 8) | 3.3 (3 to 4) |

## Without a model

Fixed scripts on the same tasks and grading, one run each ([report](../baselines/report.md)).

| Script | Check passes | + package identity | + declared limits hold | + own package imports |
| --- | --- | --- | --- | --- |
| script/no-limits | 13 | 13 | 0 | 0 |
| script/no-exact-pins | 11 | 11 | 0 | 0 |
| script/commit-date | 3 | 3 | 3 | 3 |
| script/paper-date | 3 | 3 | 3 | 1 |
| script/as-is | 0 | 0 | 0 | 0 |

## Each run

| Model | Run | Check passes | + package identity | + declared limits hold | + own package imports | Model cost |
| --- | --- | --- | --- | --- | --- | --- |
| gpt-6-luna:openai | 1 | 28 | 28 | 18 | 11 | $0.16 |
| gpt-6-luna:openai | 2 | 29 | 29 | 18 | 11 | $0.17 |
| gpt-6-luna:openai | 3 | 28 | 28 | 16 | 10 | $0.17 |
| claude-haiku-5-5:anthropic | 1 | 27 | 27 | 18 | 11 | $0.22 |
| claude-haiku-5-5:anthropic | 2 | 28 | 28 | 18 | 11 | $0.23 |
| claude-haiku-5-5:anthropic | 3 | 27 | 27 | 18 | 11 | $0.26 |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | 1 | 26 | 26 | 17 | 10 | $0.25 |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | 2 | 27 | 27 | 17 | 10 | $0.21 |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | 3 | 27 | 27 | 17 | 10 | $0.22 |
| MiniMaxAI/MiniMax-M3.1-Flash:modelrun | 1 | 26 | 26 | 19 | 11 | $0.42 |
| MiniMaxAI/MiniMax-M3.1-Flash:modelrun | 2 | 25 | 25 | 16 | 11 | $0.40 |
| MiniMaxAI/MiniMax-M3.1-Flash:modelrun | 3 | 24 | 24 | 15 | 9 | $0.35 |
| PrimeIntellect/INTELLECT-4:primeintellect | 1 | 25 | 25 | 18 | 11 | $0.24 |
| PrimeIntellect/INTELLECT-4:primeintellect | 2 | 22 | 22 | 16 | 9 | $0.24 |
| PrimeIntellect/INTELLECT-4:primeintellect | 3 | 23 | 23 | 16 | 9 | $0.25 |
| Qwen/Qwen4-35B-A3B:coreweave | 1 | 24 | 24 | 15 | 7 | $0.17 |
| Qwen/Qwen4-35B-A3B:coreweave | 2 | 22 | 22 | 16 | 9 | $0.18 |
| Qwen/Qwen4-35B-A3B:coreweave | 3 | 24 | 24 | 16 | 9 | $0.16 |
| openai/gpt-oss-120b:crusoe | 1 | 19 | 19 | 6 | 3 | $0.31 |
| openai/gpt-oss-120b:crusoe | 2 | 17 | 17 | 5 | 4 | $0.30 |
| openai/gpt-oss-120b:crusoe | 3 | 18 | 18 | 8 | 3 | $0.29 |

## Spending

Model $5.41 for the episodes in this directory, 61.5 hours of episodes, 54 failed attempts, kept in [`errors.jsonl`](errors.jsonl).
