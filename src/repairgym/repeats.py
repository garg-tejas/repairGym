"""Mean and range over repeated runs of the same models on the same tasks, without search.

The first run of a model that was already measured once is read from the base directory, the
other episodes from the repeat directory, where each carries its run number. Only runs that
finished every task are counted.

The repeat directory keeps the scored episodes in episodes.jsonl and the attempts that the
infrastructure failed in errors.jsonl. A task that never got a scored episode is listed with its
reason in unscored.jsonl; its run is still counted, with that task not repaired.
"""

import json
from pathlib import Path

from repairgym import grading, records, report


def episodes(base: Path, run_dir: Path) -> list[dict]:
    """Finished episodes without search of the repeated models, each with a run number."""
    later = [e for e in records.read(run_dir / "episodes.jsonl") if e["error"] is None]
    # A model's first run can be the one in base, if the directory does not hold its own.
    models = {e["model"] for e in later} - {e["model"] for e in later if e["run"] == 1}
    first = [
        e | {"run": 1}
        for e in records.read(base / "episodes.jsonl")
        if e["error"] is None and e["model"] in models and not e["search"]
    ]
    return first + later


def split(run_dir: Path) -> None:
    """Move failed attempts from episodes.jsonl to errors.jsonl, each line as it was written."""
    path = run_dir / "episodes.jsonl"
    scored, failed, seen = [], [], set()
    for line in path.read_text().splitlines(keepends=True):
        episode = json.loads(line)
        if episode["error"] is not None:
            failed.append(line)
            continue
        key = episode["model"], episode.get("run"), episode["repo_url"]
        if key in seen:
            raise ValueError(f"two scored episodes for {key}")
        seen.add(key)
        scored.append(line)
    with (run_dir / "errors.jsonl").open("a") as errors:
        errors.writelines(failed)
    path.write_text("".join(scored))


def unscored(run_dir: Path) -> list[dict]:
    path = run_dir / "unscored.jsonl"
    return records.read(path) if path.exists() else []


def collect(base: Path, run_dir: Path) -> None:
    """Split off failed attempts and write evidence.json, keeping the verdicts already given."""
    split(run_dir)
    old = {"packages": {}}
    for directory in (base, run_dir):
        path = directory / "evidence.json"
        if path.exists():
            old["packages"] |= json.loads(path.read_text())["packages"]
    evidence = grading.gather(records.read(base / "tasks.jsonl"), episodes(base, run_dir), old)
    text = json.dumps(evidence, indent=1, sort_keys=True) + "\n"
    (run_dir / "evidence.json").write_text(text)


def summary(
    tasks: list[dict], finished: list[dict], grades: list[dict], missing: list[dict] = ()
) -> list[dict]:
    """Per model: the complete runs and, for each grading level, the tasks repaired in each."""
    urls = {t["repo_url"] for t in tasks}
    done: dict[tuple, dict] = {}
    for episode in finished:
        done.setdefault((episode["model"], episode["run"]), {})[episode["repo_url"]] = episode
    covered = {key: set(episodes) for key, episodes in done.items()}
    for task in missing:
        covered.setdefault((task["model"], task["run"]), set()).add(task["repo_url"])
    level = {
        (g["model"], g["run"], g["repo_url"]): grading.LEVELS.index(g["level"]) for g in grades
    }
    rows = []
    for model in sorted({model for model, _ in done}):
        runs = sorted(run for m, run in done if m == model and urls <= covered[m, run])
        counts = [
            [sum(level.get((model, run, url), -1) >= i for url in urls) for run in runs]
            for i in range(len(grading.LEVELS))
        ]
        costs = [
            sum(e["usage"].get("usd_model", 0) for e in done[model, run].values()) for run in runs
        ]
        rows.append(
            {"model": model, "runs": runs, "counts": counts, "costs": costs, "tasks": len(urls)}
        )
    return sorted(rows, key=lambda row: -mean(row["counts"][0]))


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def spread(values: list[int]) -> str:
    """Mean and range, for example "22.3 (21 to 24)"."""
    if not values:
        return "-"
    return f"{mean(values):.1f} ({min(values)} to {max(values)})"


def graded(base: Path, run_dir: Path) -> tuple[list[dict], list[dict]]:
    finished = episodes(base, run_dir)
    evidence = json.loads((run_dir / "evidence.json").read_text())
    return finished, [grading.assess(e, evidence) for e in grading.passing(finished)]


def scripted(base: Path, script_dir: Path, tasks: list[dict]) -> list[dict]:
    """Rows for the scripts without a model, if their results are there."""
    if not (script_dir / "episodes.jsonl").exists():
        return []
    return summary(tasks, *graded(base, script_dir))


def write_report(base: Path, run_dir: Path) -> str:
    """Write strict.jsonl and report.md."""
    tasks = records.read(base / "tasks.jsonl")
    finished, grades = graded(base, run_dir)
    (run_dir / "strict.jsonl").write_text(
        "".join(json.dumps(g, sort_keys=True) + "\n" for g in grades)
    )
    missing = unscored(run_dir)
    rows = summary(tasks, finished, grades, missing)
    scripts = scripted(base, run_dir.parent / "baselines", tasks)
    headers = [
        "Check passes",
        "+ package identity",
        "+ declared limits hold",
        "+ own package imports",
    ]
    failed = records.read(run_dir / "errors.jsonl")
    everything = records.read(run_dir / "episodes.jsonl") + failed
    cost = sum(e["usage"].get("usd_model", 0) for e in everything)
    text = (
        "\n\n".join(
            [
                "# Repeated runs",
                f"The same {len(tasks)} tasks, without search. Tasks repaired, as the mean over "
                "complete runs with the lowest and highest run. Levels are those of "
                "[`grading.py`](../../src/repairgym/grading.py).",
                report.table(
                    ["Model", "Runs", *headers],
                    [
                        [row["model"], len(row["runs"]), *(spread(c) for c in row["counts"])]
                        for row in rows
                    ],
                ),
                *(
                    [
                        "## Without a model",
                        "Fixed scripts on the same tasks and grading, one run each "
                        "([report](../baselines/report.md)).",
                        report.table(
                            ["Script", *headers],
                            [[row["model"], *(c[0] for c in row["counts"])] for row in scripts],
                        ),
                    ]
                    if scripts
                    else []
                ),
                "## Each run",
                report.table(
                    ["Model", "Run", *headers, "Model cost"],
                    [
                        [
                            row["model"],
                            run,
                            *(counts[i] for counts in row["counts"]),
                            f"${row['costs'][i]:.2f}",
                        ]
                        for row in rows
                        for i, run in enumerate(row["runs"])
                    ],
                ),
                "## Spending",
                f"Model ${cost:.2f} for the episodes in this directory, "
                f"{sum(e['seconds'] for e in everything) / 3600:.1f} hours of episodes, "
                f"{len(failed)} failed attempts, kept in [`errors.jsonl`](errors.jsonl).",
                *(
                    [
                        "## Never scored",
                        "Counted as not repaired.",
                        report.table(
                            ["Model", "Run", "Task", "Reason"],
                            [[m["model"], m["run"], m["repo_url"], m["reason"]] for m in missing],
                        ),
                    ]
                    if missing
                    else []
                ),
            ]
        )
        + "\n"
    )
    (run_dir / "report.md").write_text(text)
    return text
