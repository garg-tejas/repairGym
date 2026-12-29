"""Write the static results site from the result files.

Only what is needed to follow an attempt is published: the task's installer log, the agent's tool
calls, the recipe and the grades. Tool output and the models' prose are left out, because they
quote third-party READMEs and search results, which carry people's names and profile links.
"""

import json
import re
from pathlib import Path

from repairgym import records, repeats
from repairgym.agent import redacted
from repairgym.grading import LEVELS

TEMPLATE = Path(__file__).with_name("site.html")
PROFILE_LINK = re.compile(r"(linkedin\.com/in|twitter\.com|x\.com)/[\w%-]+")
OUTCOME = re.compile(
    r"^(clone_failed|no_install_file|conda_only|install_failed|import_failed|deps_installed|"
    r"imports)\b[^\n]*|^Rejected: [^\n]*|^Graded: [^\n]*|^exit code -?\d+"
)


def public(text: str) -> str:
    return PROFILE_LINK.sub(r"\1/<profile>", redacted(text))


def steps(transcript: list[dict]) -> list[dict]:
    """Each tool call with the headline of its result, not the result itself."""
    calls, found = [], []
    for message in transcript:
        if message["role"] == "assistant":
            calls += message.get("calls", [])
        elif message["role"] == "tool":
            headline = OUTCOME.match(message["content"])
            found.append(headline[0] if headline else "")
    return [
        {"tool": name, "arguments": public(arguments), "result": public(result)}
        for (name, arguments), result in zip(calls, found, strict=False)
    ]


def attempt(episode: dict, strict: dict) -> dict:
    grade = episode.get("grade")
    return {
        "run": episode["run"],
        "model": episode["model"],
        "search": episode["search"],
        "level": strict.get("level"),
        "why": strict.get("why"),
        "outcome": grade["outcome"] if grade else None,
        "reason": grade["reason"] if grade else None,
        "versions": grade["versions"] if grade else {},
        "log": public(grade["log"][-2000:]) if grade else "",
        "recipe": episode.get("recipe"),
        "steps": steps(episode.get("transcript", [])),
    }


def payload(run_dir: Path, repeat_dir: Path | None = None) -> dict:
    tasks = records.read(run_dir / "tasks.jsonl")
    scripts = (
        repeats.scripted(run_dir, repeat_dir.parent / "baselines", tasks) if repeat_dir else []
    )
    attempts = {}
    repeated = []
    if repeat_dir and (repeat_dir / "evidence.json").exists():
        again, strict = repeats.graded(run_dir, repeat_dir)
        repeated = repeats.summary(tasks, again, strict, repeats.unscored(repeat_dir))
        later = {(g["repo_url"], g["model"], g["run"]): g for g in strict}
        for episode in sorted(again, key=lambda e: (e["repo_url"], e["model"], e["run"])):
            key = (episode["repo_url"], episode["model"], episode["run"])
            attempts.setdefault(key[0], []).append(attempt(episode, later.get(key, {})))
    return {
        "levels": LEVELS,
        "unscored": len(repeats.unscored(repeat_dir)) if repeated else 0,
        "repeats": [
            {
                "model": row["model"],
                "runs": len(row["runs"]),
                "scores": [repeats.spread(counts) for counts in row["counts"]],
            }
            for row in repeated
        ],
        "scripts": [
            {
                "script": row["model"].removeprefix("script/"),
                "scores": [counts[0] for counts in row["counts"]],
            }
            for row in scripts
        ],
        "tasks": [
            {
                "repo_url": task["repo_url"],
                "commit": task["commit"],
                "arxiv_id": task["arxiv_id"],
                "outcome": task["outcome"],
                "reason": task["reason"],
                "files": task["files"],
                "log": public(task["log"][-3000:]),
                "attempts": attempts.get(task["repo_url"], []),
            }
            for task in tasks
        ],
    }


def build(run_dir: Path, out: Path, repeat_dir: Path | None = None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    data = json.dumps(payload(run_dir, repeat_dir), sort_keys=True, separators=(",", ":"))
    (out / "data.js").write_text(f"window.REPAIRGYM = {data};\n")
    (out / "index.html").write_text(TEMPLATE.read_text())
    (out / ".nojekyll").write_text("")
