# Repeated runs

The same 50 tasks, without search. Tasks repaired, as the mean over complete runs with the lowest and highest run. Levels are those of [`grading.py`](../../src/repairgym/grading.py).

| Model | Runs | Check passes | + package identity | + declared limits hold | + own package imports |
| --- | --- | --- | --- | --- | --- |
| gpt-6-luna:openai | 3 | 27.7 (27 to 29) | 27.7 (27 to 29) | 17.0 (17 to 17) | 10.7 (10 to 11) |
| claude-haiku-5-5:anthropic | 3 | 27.0 (26 to 28) | 27.0 (26 to 28) | 18.7 (18 to 19) | 12.3 (12 to 13) |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | 3 | 22.0 (18 to 24) | 22.0 (18 to 24) | 15.3 (14 to 16) | 10.0 (9 to 11) |
| openai/gpt-oss-120b:crusoe | 3 | 13.3 (11 to 15) | 13.3 (11 to 15) | 6.3 (5 to 7) | 3.7 (3 to 4) |
| MiniMaxAI/MiniMax-M3.1-Flash:modelrun | 3 | 10.7 (10 to 11) | 10.7 (10 to 11) | 7.3 (6 to 9) | 6.3 (5 to 8) |
| Qwen/Qwen3-Coder-Next:parasail | 3 | 9.3 (8 to 10) | 9.0 (8 to 10) | 4.7 (4 to 6) | 3.0 (2 to 4) |

## Each run

| Model | Run | Check passes | + package identity | + declared limits hold | + own package imports | Model cost |
| --- | --- | --- | --- | --- | --- | --- |
| gpt-6-luna:openai | 1 | 29 | 29 | 17 | 10 | $0.14 |
| gpt-6-luna:openai | 2 | 27 | 27 | 17 | 11 | $0.14 |
| gpt-6-luna:openai | 3 | 27 | 27 | 17 | 11 | $0.15 |
| claude-haiku-5-5:anthropic | 1 | 27 | 27 | 18 | 12 | $0.20 |
| claude-haiku-5-5:anthropic | 2 | 28 | 28 | 19 | 12 | $0.21 |
| claude-haiku-5-5:anthropic | 3 | 26 | 26 | 19 | 13 | $0.18 |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | 1 | 24 | 24 | 16 | 11 | $0.18 |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | 2 | 24 | 24 | 16 | 9 | $0.15 |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | 3 | 18 | 18 | 14 | 10 | $0.17 |
| openai/gpt-oss-120b:crusoe | 1 | 14 | 14 | 5 | 4 | $0.20 |
| openai/gpt-oss-120b:crusoe | 2 | 15 | 15 | 7 | 4 | $0.20 |
| openai/gpt-oss-120b:crusoe | 3 | 11 | 11 | 7 | 3 | $0.21 |
| MiniMaxAI/MiniMax-M3.1-Flash:modelrun | 1 | 10 | 10 | 6 | 5 | $0.43 |
| MiniMaxAI/MiniMax-M3.1-Flash:modelrun | 2 | 11 | 11 | 9 | 8 | $0.43 |
| MiniMaxAI/MiniMax-M3.1-Flash:modelrun | 3 | 11 | 11 | 7 | 6 | $0.44 |
| Qwen/Qwen3-Coder-Next:parasail | 1 | 10 | 10 | 6 | 3 | $0.32 |
| Qwen/Qwen3-Coder-Next:parasail | 2 | 10 | 9 | 4 | 4 | $0.33 |
| Qwen/Qwen3-Coder-Next:parasail | 3 | 8 | 8 | 4 | 2 | $0.32 |

## Spending

Model $4.51 for the episodes in this directory, 47.6 hours of episodes, 343 failed attempts, kept in [`errors.jsonl`](errors.jsonl).

## Never scored

Counted as not repaired.

| Model | Run | Task | Reason |
| --- | --- | --- | --- |
| Qwen/Qwen3-Coder-Next:parasail | 2 | https://github.com/HarryShomer/LPFormer | no scored attempt: the sandbox stopped responding after a long build, also after the harness fix |
| claude-haiku-5-5:anthropic | 3 | https://github.com/microsoft/MOFDiff | not scored: that session reached its $2 sandbox cap |
| claude-haiku-5-5:anthropic | 3 | https://github.com/huangyangyi/TeCH | not scored: that session reached its $2 sandbox cap |
| claude-haiku-5-5:anthropic | 3 | https://github.com/HarryShomer/LPFormer | not scored: that session reached its $2 sandbox cap |
| claude-haiku-5-5:anthropic | 3 | https://github.com/facebookresearch/audiocraft | not scored: that session reached its $2 sandbox cap |
