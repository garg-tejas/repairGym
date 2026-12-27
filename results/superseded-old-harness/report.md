# Repeated runs

The same 50 tasks, without search. Tasks repaired, as the mean over complete runs with the lowest and highest run. Levels are those of [`grading.py`](../../src/repairgym/grading.py).

| Model | Runs | Check passes | + package identity | + declared limits hold | + own package imports |
| --- | --- | --- | --- | --- | --- |
| gpt-6-luna:openai | 3 | 28.3 (27 to 30) | 28.3 (27 to 30) | 16.0 (16 to 16) | 9.7 (9 to 10) |
| claude-haiku-5-5:anthropic | 3 | 26.7 (26 to 27) | 26.7 (26 to 27) | 17.7 (17 to 18) | 11.3 (11 to 12) |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | 3 | 22.3 (19 to 24) | 22.3 (19 to 24) | 14.3 (13 to 15) | 9.0 (8 to 10) |
| MiniMaxAI/MiniMax-M3.1-Flash:modelrun | 3 | 19.3 (18 to 21) | 19.3 (18 to 21) | 12.7 (12 to 13) | 8.7 (8 to 9) |
| openai/gpt-oss-120b:crusoe | 3 | 16.3 (16 to 17) | 16.0 (16 to 16) | 7.7 (7 to 9) | 3.7 (3 to 4) |
| Qwen/Qwen3-Coder-Next:parasail | 3 | 9.3 (8 to 10) | 9.0 (8 to 10) | 4.0 (3 to 5) | 2.3 (2 to 3) |

## Each run

| Model | Run | Check passes | + package identity | + declared limits hold | + own package imports | Model cost |
| --- | --- | --- | --- | --- | --- | --- |
| gpt-6-luna:openai | 1 | 30 | 30 | 16 | 9 | $0.14 |
| gpt-6-luna:openai | 2 | 28 | 28 | 16 | 10 | $0.14 |
| gpt-6-luna:openai | 3 | 27 | 27 | 16 | 10 | $0.15 |
| claude-haiku-5-5:anthropic | 1 | 27 | 27 | 17 | 11 | $0.20 |
| claude-haiku-5-5:anthropic | 2 | 27 | 27 | 18 | 11 | $0.21 |
| claude-haiku-5-5:anthropic | 3 | 26 | 26 | 18 | 12 | $0.18 |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | 1 | 24 | 24 | 15 | 10 | $0.18 |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | 2 | 24 | 24 | 15 | 8 | $0.15 |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | 3 | 19 | 19 | 13 | 9 | $0.17 |
| MiniMaxAI/MiniMax-M3.1-Flash:modelrun | 1 | 18 | 18 | 12 | 8 | $0.46 |
| MiniMaxAI/MiniMax-M3.1-Flash:modelrun | 2 | 19 | 19 | 13 | 9 | $0.41 |
| MiniMaxAI/MiniMax-M3.1-Flash:modelrun | 3 | 21 | 21 | 13 | 9 | $0.39 |
| openai/gpt-oss-120b:crusoe | 1 | 16 | 16 | 9 | 4 | $0.20 |
| openai/gpt-oss-120b:crusoe | 2 | 16 | 16 | 7 | 3 | $0.20 |
| openai/gpt-oss-120b:crusoe | 3 | 17 | 16 | 7 | 4 | $0.21 |
| Qwen/Qwen3-Coder-Next:parasail | 1 | 10 | 10 | 5 | 2 | $0.32 |
| Qwen/Qwen3-Coder-Next:parasail | 2 | 10 | 9 | 3 | 3 | $0.33 |
| Qwen/Qwen3-Coder-Next:parasail | 3 | 8 | 8 | 4 | 2 | $0.32 |

## Spending

Model $4.39 for the episodes in this directory, 48.2 hours of episodes, 227 failed attempts, kept in [`errors.jsonl`](errors.jsonl).

## Never scored

Counted as not repaired.

| Model | Run | Task | Reason |
| --- | --- | --- | --- |
| Qwen/Qwen3-Coder-Next:parasail | 2 | https://github.com/HarryShomer/LPFormer | no scored attempt: the sandbox stopped responding after a long build, also after the harness fix |
| claude-haiku-5-5:anthropic | 3 | https://github.com/microsoft/MOFDiff | tried, stopped by sandbox errors; not rerun within its session's $2 sandbox cap |
| claude-haiku-5-5:anthropic | 3 | https://github.com/huangyangyi/TeCH | tried, stopped by sandbox errors; not rerun within its session's $2 sandbox cap |
| claude-haiku-5-5:anthropic | 3 | https://github.com/HarryShomer/LPFormer | tried, stopped by sandbox errors; not rerun within its session's $2 sandbox cap |
| claude-haiku-5-5:anthropic | 3 | https://github.com/facebookresearch/audiocraft | tried, stopped by sandbox errors; not rerun within its session's $2 sandbox cap |
