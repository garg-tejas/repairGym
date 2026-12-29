# Scripts without a model

Fixed scripts, defined in [`baselines.py`](../../src/repairgym/baselines.py), on the same tasks, sandbox and grading as the models. One run each. The last row counts a task if any of the scripts repaired it.

| Script | Check passes | + package identity | + declared limits hold | + imports |
| --- | --- | --- | --- | --- |
| as-is | 0 | 0 | 0 | 0 |
| no-exact-pins | 11 | 11 | 0 | 0 |
| no-limits | 13 | 13 | 0 | 0 |
| commit-date | 3 | 3 | 3 | 3 |
| paper-date | 3 | 3 | 3 | 1 |
| any script | 16 | 16 | 5 | 3 |

1.6 sandbox hours, no model cost, 0 failed attempts, kept in [`errors.jsonl`](errors.jsonl).
