"""Repairs by fixed scripts, with no model, on the same tasks, sandbox and grading.

Each script turns a task into one recipe without looking at the outcome of any install:

  as-is             the empty recipe: what passes with no change at all
  no-exact-pins     every "==" pin on a declared dependency removed, other limits kept
  no-limits         every version limit on a declared dependency removed
  commit-date       no package uploaded after the date of the task's commit
  paper-date        no package uploaded after the date the paper appeared on arXiv

The two dated scripts also choose a Python: a version the repository pins, else the newest one that
had been out for a year on that date and that the project allows. A recipe cannot ask for a date,
so the check takes it apart from the recipe.
"""

import json
import re
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

import httpx

from repairgym import check, grading, records, repeats, report, sandbox

SCRIPTS = ("as-is", "no-exact-pins", "no-limits", "commit-date", "paper-date")
PREFIX = "script/"
# The day each CPython version was released.
PYTHON_RELEASED = {
    "3.8": date(2019, 10, 14),
    "3.9": date(2020, 10, 5),
    "3.10": date(2021, 10, 4),
    "3.11": date(2022, 10, 24),
    "3.12": date(2023, 10, 2),
    "3.13": date(2024, 10, 7),
    "3.14": date(2025, 10, 7),
}
# Libraries take a while to publish builds for a new Python.
SETTLED = timedelta(days=365)
ATTEMPTS = 3


def unpinned(repo: Path, keep_ranges: bool) -> list[str]:
    """Overrides that lift the exact pins, or every limit, of the declared dependencies."""
    limits: dict[str, list[str]] = {}
    extras: dict[str, set[str]] = {}
    for requirement in grading.declared_requirements(repo):
        name = check.normalize_name(requirement.name)
        extras.setdefault(name, set()).update(requirement.extras)
        limits.setdefault(name, []).extend(str(spec) for spec in requirement.specifier)
    overrides = []
    for name, specifiers in sorted(limits.items()):
        exact = [spec for spec in specifiers if grading.exact_pin(spec)]
        if not (exact if keep_ranges else specifiers):
            continue
        kept = sorted(set(specifiers) - set(exact)) if keep_ranges else []
        extra = f"[{','.join(sorted(extras[name]))}]" if extras[name] else ""
        overrides.append(f"{name}{extra}{','.join(kept)}")
    return overrides


def dated_python(repo: Path, on: date) -> str | None:
    """The Python to ask for, or None to leave the choice to the check."""
    environment = "".join(
        check.read_text(repo / name) for name in ("environment.yml", "environment.yaml")
    )
    pinned = re.search(r"^\s*-\s*python\s*=+\s*3\.\d+", environment, re.MULTILINE)
    if pinned or re.match(r"\s*3\.\d+", check.read_text(repo / ".python-version")):
        return None
    requires = None
    if check.detect(repo)["packaged"]:
        requires = check.load_pyproject(repo).get("project", {}).get("requires-python")
    fits = [
        version
        for version, released in PYTHON_RELEASED.items()
        if released + SETTLED <= on and (not requires or check.allows(requires, version))
    ]
    return fits[-1] if fits else None


def commit_time(url: str, commit: str) -> str:
    with tempfile.TemporaryDirectory() as directory:

        def git(*arguments: str) -> str:
            command = ["git", "-C", directory, *arguments]
            done = subprocess.run(command, check=True, capture_output=True, text=True, timeout=600)
            return done.stdout

        git("init", "-q")
        git("fetch", "-q", "--depth", "1", "--filter=blob:none", url, commit)
        stamp = git("log", "-1", "--format=%ct", "FETCH_HEAD")
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(stamp)))


def plan(tasks: list[dict], published: dict[str, str]) -> list[dict]:
    """Every script's recipe for every task, settled before anything is installed."""
    planned = []
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        for task in tasks:
            with tempfile.TemporaryDirectory() as directory:
                repo = Path(directory)
                files = [*task["files"], ".python-version"]
                grading.fetch_repository(task["repo_url"], task["commit"], files, repo, client)
                recipes = {
                    "as-is": ({}, None),
                    "no-exact-pins": ({"overrides": unpinned(repo, keep_ranges=True)}, None),
                    "no-limits": ({"overrides": unpinned(repo, keep_ranges=False)}, None),
                }
                dates = {
                    "commit-date": commit_time(task["repo_url"], task["commit"]),
                    "paper-date": published[task["arxiv_id"]],
                }
                for script, until in dates.items():
                    python = dated_python(repo, date.fromisoformat(until[:10]))
                    recipes[script] = ({"python": python} if python else {}, until)
            for script, (recipe, until) in recipes.items():
                planned.append(
                    {
                        "repo_url": task["repo_url"],
                        "commit": task["commit"],
                        "model": PREFIX + script,
                        "recipe": check.validate_recipe(
                            {key: value for key, value in recipe.items() if value}
                        ),
                        "exclude_newer": until,
                    }
                )
    return planned


def grade(item: dict, factory: sandbox.Factory) -> dict:
    """One recipe in a fresh sandbox, as a submitted one is graded."""
    spec = {key: item[key] for key in ("repo_url", "commit", "recipe", "exclude_newer")}
    record = {key: item[key] for key in ("repo_url", "model", "recipe", "exclude_newer")}
    record |= {"run": 1, "search": False, "transcript": [], "usage": {}, "error": None}
    started = time.monotonic()
    try:
        with sandbox.opened(factory) as box:
            result = sandbox.run_check(box, spec)
        passed = result["outcome"] in ("imports", "deps_installed")
        record |= {"reward": float(passed and result["commit"] == item["commit"]), "grade": result}
    except Exception as error:
        record |= {"reward": 0.0, "grade": None, "error": f"{type(error).__name__}: {error}"}
    return record | {"seconds": round(time.monotonic() - started, 1)}


def run(run_dir: Path, factory: sandbox.Factory, concurrency: int, log=print) -> None:
    """Grade every planned recipe not yet graded, running again what the sandbox failed."""
    path = run_dir / "episodes.jsonl"
    planned = records.read(run_dir / "plan.jsonl")
    for _ in range(ATTEMPTS):
        done = {(e["repo_url"], e["model"]) for e in records.read(path) if e["error"] is None}
        todo = [item for item in planned if (item["repo_url"], item["model"]) not in done]
        with ThreadPoolExecutor(concurrency) as pool:
            for future in as_completed([pool.submit(grade, item, factory) for item in todo]):
                record = future.result()
                records.append(path, record)
                outcome = record["error"] or record["grade"]["outcome"]
                log(f"{record['model']} {record['repo_url']}: {outcome} {record['seconds']}s")


def counts(rows: list[dict], grades: list[dict]) -> dict[str, list[int]]:
    """Tasks each script repaired at each level, and at least one script."""
    reached = {(g["model"], g["repo_url"]): grading.LEVELS.index(g["level"]) for g in grades}
    urls = {e["repo_url"] for e in rows}
    models = [PREFIX + script for script in SCRIPTS]
    found = {
        model: [
            sum(reached.get((model, url), -1) >= i for url in urls)
            for i in range(len(grading.LEVELS))
        ]
        for model in models
    }
    found["any script"] = [
        sum(any(reached.get((model, url), -1) >= i for model in models) for url in urls)
        for i in range(len(grading.LEVELS))
    ]
    return found


def write_report(base: Path, run_dir: Path) -> str:
    """Write strict.jsonl and report.md. Errors stay apart, as for the models."""
    finished, grades = repeats.graded(base, run_dir)
    (run_dir / "strict.jsonl").write_text(
        "".join(json.dumps(g, sort_keys=True) + "\n" for g in grades)
    )
    everything = finished + records.read(run_dir / "errors.jsonl")
    headers = ["Check passes", "+ package identity", "+ declared limits hold", "+ imports"]
    text = (
        "\n\n".join(
            [
                "# Scripts without a model",
                "Fixed scripts, defined in [`baselines.py`](../../src/repairgym/baselines.py), "
                "on the same tasks, sandbox and grading as the models. One run each. The last "
                "row counts a task if any of the scripts repaired it.",
                report.table(
                    ["Script", *headers],
                    [
                        [name.removeprefix(PREFIX), *row]
                        for name, row in counts(finished, grades).items()
                    ],
                ),
                f"{sum(e['seconds'] for e in everything) / 3600:.1f} sandbox hours, no model cost, "
                f"{len(everything) - len(finished)} failed attempts, kept in "
                "[`errors.jsonl`](errors.jsonl).",
            ]
        )
        + "\n"
    )
    (run_dir / "report.md").write_text(text)
    return text


def published_dates(results: Path) -> dict[str, str]:
    return {
        paper["arxiv_id"]: paper["published"]
        for path in sorted(results.glob("*/papers.jsonl"))
        for paper in records.read(path)
    }
