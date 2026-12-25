# Repair report

Tasks: 50. Tasks finished by every arm, which the table uses: 50. Tasks repaired by at least one arm: 25.

| Model | Search | Tasks it searched on | Submitted | Repaired (95% CI) | of which the package imports | of which no exact pin changed | Model cost per task |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Qwen/Qwen3.5-9B:primeintellect | no | - | 12 | 8/50 = 16% (95% CI 8% to 29%) | 6 | 4 | $0.0058 |
| Qwen/Qwen3.5-9B:primeintellect | yes | 35 | 16 | 11/50 = 22% (95% CI 13% to 35%) | 7 | 6 | $0.0062 |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | no | - | 36 | 24/50 = 48% (95% CI 35% to 61%) | 14 | 16 | $0.0036 |
| deepseek-ai/DeepSeek-V4.1-Flash:wafer | yes | 7 | 39 | 23/50 = 46% (95% CI 33% to 60%) | 14 | 18 | $0.0036 |
| zai-org/GLM-5.3-Flash:wafer | no | - | 37 | 21/50 = 42% (95% CI 29% to 56%) | 10 | 15 | $0.0068 |
| zai-org/GLM-5.3-Flash:wafer | yes | 2 | 34 | 22/50 = 44% (95% CI 31% to 58%) | 13 | 17 | $0.0082 |

Passing episodes graded again after the check was changed: 113, of which 4 no longer pass.

## With against without search, same tasks

- Qwen/Qwen3.5-9B:primeintellect: repaired only with search 7, only without 4
- deepseek-ai/DeepSeek-V4.1-Flash:wafer: repaired only with search 1, only without 2
- zai-org/GLM-5.3-Flash:wafer: repaired only with search 3, only without 2

## Spending

Model $1.71, 69 searches, 13.6 hours of episodes, 2 failed attempts that were run again.
