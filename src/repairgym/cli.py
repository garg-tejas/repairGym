"""Command line entry point. Each stage reads and appends files in one run directory."""

import argparse
import functools
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import httpx

from repairgym import (
    agent,
    audit,
    baselines,
    charts,
    grading,
    papers,
    records,
    repeats,
    report,
    repos,
    sandbox,
    site,
    tasks,
)
from repairgym.env import MAX_SEARCHES, MAX_STEPS, SUCCESS, RepairEnv
from repairgym.exa import Exa

KEYS_HINT = (
    "Keys are read from E2B_API_KEY and EXA_API_KEY; repair also reads HF_TOKEN, OPENAI_API_KEY or "
    "ANTHROPIC_API_KEY, according to the models."
)


def new_file(path: Path) -> Path:
    if path.exists():
        sys.exit(f"{path} already exists; use a new --dir to draw another sample")
    return path


def save_selection(path: Path, chosen: list[dict], rule: str) -> None:
    for paper in chosen:
        records.append(path, paper)
    (path.parent / "selection.json").write_text(json.dumps({"rule": rule}) + "\n")


def collect(args: argparse.Namespace) -> None:
    path = new_file(args.dir / "papers.jsonl")
    with httpx.Client(timeout=90, follow_redirects=True) as client:
        window = papers.fetch_window(args.start, args.end, client)
    chosen = papers.sample(window, args.count, args.seed)
    save_selection(
        path,
        chosen,
        f"Uniform random sample (seed {args.seed}) of {len(chosen)} of the {len(window)} cs.LG or "
        f"cs.CL papers submitted to arXiv from {args.start} to {args.end}.",
    )
    print(f"sampled {len(chosen)} of {len(window)} papers into {path}")


def collect_popular(args: argparse.Namespace) -> None:
    path = new_file(args.dir / "papers.jsonl")
    with httpx.Client(timeout=90, follow_redirects=True) as client:
        upvotes = {}
        for month in args.months:
            upvotes |= dict(papers.top_upvoted(month, args.per_month, client))
        chosen = papers.fetch_ids(list(upvotes), client)
    # Lookup stops early under --max-papers, so shuffle to keep every prefix a fair draw.
    chosen = papers.sample(chosen, len(chosen), args.seed)
    for paper in chosen:
        paper["upvotes"] = upvotes[paper["arxiv_id"]]
    save_selection(
        path,
        chosen,
        f"The {args.per_month} most upvoted Hugging Face Daily Papers of each of the months "
        f"{', '.join(args.months)}, with upvotes as of {date.today()}. "
        "Popular papers, not a representative sample.",
    )
    print(f"selected {len(chosen)} papers into {path}")


def compare(args: argparse.Namespace) -> None:
    text = report.cohort_report(
        [
            (
                run_dir.name,
                json.loads((run_dir / "selection.json").read_text())["rule"],
                records.read(run_dir / "repos.jsonl"),
                records.read(run_dir / "audit.jsonl"),
            )
            for run_dir in args.dirs
        ]
    )
    args.out.write_text(text)
    print(text)


def resolve(args: argparse.Namespace) -> None:
    path = args.dir / "repos.jsonl"
    seen = {r["arxiv_id"] for r in records.read(path)}
    found = sum(bool(r["repo_url"]) for r in records.read(path))
    looked_up = len(seen)
    exa = Exa()
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        for paper in records.read(args.dir / "papers.jsonl"):
            if args.max_repos is not None and found >= args.max_repos:
                break
            if args.max_papers is not None and looked_up >= args.max_papers:
                break
            if paper["arxiv_id"] in seen:
                continue
            try:
                result = repos.resolve(paper, exa, client)
            except httpx.HTTPError as error:
                print(f"{paper['arxiv_id']}: not recorded, will retry: {error}")
                continue
            records.append(path, result)
            looked_up += 1
            found += bool(result["repo_url"])
            print(f"{paper['arxiv_id']}: {result['repo_url'] or 'no verified repository'}")


def run_audit(args: argparse.Namespace) -> None:
    audit.run_audit(
        records.read(args.dir / "repos.jsonl"),
        args.dir / "audit.jsonl",
        lambda: sandbox.E2BSandbox(args.template),
        concurrency=args.concurrency,
        limit=args.limit,
    )


def write_report(args: argparse.Namespace) -> None:
    text = report.audit_report(
        records.read(args.dir / "papers.jsonl"),
        records.read(args.dir / "repos.jsonl"),
        records.read(args.dir / "audit.jsonl"),
    )
    (args.dir / "report.md").write_text(text)
    print(text)


def select_tasks(args: argparse.Namespace) -> None:
    """Take failures in shuffled order until enough of them still fail with an empty recipe."""
    path = new_file(args.dir / "tasks.jsonl")
    results = [r for d in args.sources for r in report.latest(records.read(d / "audit.jsonl"))]
    candidates, excluded = tasks.eligible(results)
    chosen, passed, tried = [], 0, 0
    queue = tasks.shuffled(candidates, args.seed)

    def still_fails(task: dict) -> bool:
        spec = {"repo_url": task["repo_url"], "commit": task["commit"]}
        with sandbox.opened(lambda: sandbox.E2BSandbox(args.template)) as box:
            return sandbox.run_check(box, spec)["outcome"] not in SUCCESS

    with ThreadPoolExecutor(audit.DEFAULT_CONCURRENCY) as pool:
        while queue and len(chosen) < args.count:
            batch = queue[: args.count - len(chosen)]
            queue = queue[len(batch) :]
            for task, fails in zip(batch, pool.map(still_fails, batch), strict=True):
                tried += 1
                passed += not fails
                if fails:
                    chosen.append(task)
    for task in chosen:
        records.append(path, task)
    selection = {
        "rule": f"Failures from {', '.join(d.name for d in args.sources)}, shuffled with seed "
        f"{args.seed}, taken until {args.count} still failed at the same commit.",
        "failures": len(candidates) + sum(excluded.values()),
        "excluded": dict(excluded),
        "eligible": len(candidates),
        "tried": tried,
        "passed_without_a_recipe": passed,
        "chosen": len(chosen),
    }
    (args.dir / "selection.json").write_text(json.dumps(selection, indent=2) + "\n")
    print(json.dumps(selection, indent=2))


def write_repair_report(run_dir: Path) -> None:
    todo = records.read(run_dir / "tasks.jsonl")
    text = report.repair_report(todo, records.read(run_dir / "episodes.jsonl"))
    (run_dir / "report.md").write_text(text)
    print(text)


def regrade(args: argparse.Namespace) -> None:
    """Grade every passing recipe again in fresh sandboxes, after the check has changed."""
    path = args.dir / "episodes.jsonl"
    episodes = records.read(path)
    commits = {t["repo_url"]: t["commit"] for t in records.read(args.dir / "tasks.jsonl")}

    def key(episode: dict) -> str:
        url = episode["repo_url"]
        spec = {"repo_url": url, "commit": commits[url], "recipe": episode["recipe"]}
        return json.dumps(spec, sort_keys=True)

    def grade(spec: str) -> dict:
        with sandbox.opened(lambda: sandbox.E2BSandbox(args.template)) as box:
            return sandbox.run_check(box, json.loads(spec))

    passed = [e for e in episodes if e["error"] is None and e["reward"] > 0]
    specs = sorted({key(e) for e in passed})
    with ThreadPoolExecutor(args.concurrency) as pool:
        grades = dict(zip(specs, pool.map(grade, specs), strict=True))
    for episode in passed:
        result = grades[key(episode)]
        episode |= {"grade": result, "reward": float(result["outcome"] in SUCCESS)}
        episode["regraded"] = True
        if not episode["reward"]:
            print(f"{episode['repo_url']}: {result['outcome']} ({result['reason']})")
    path.write_text("".join(json.dumps(e, sort_keys=True) + "\n" for e in episodes))
    write_repair_report(args.dir)


def strict_grades(args: argparse.Namespace) -> None:
    if args.collect:
        grading.collect(args.dir)
    print(grading.grade_run(args.dir))


def build_site(args: argparse.Namespace) -> None:
    site.build(args.dir, args.out, args.repeats)


def draw(args: argparse.Namespace) -> None:
    charts.write(args.results, args.out)


def chat_model(name: str) -> agent.Model:
    """The suffix says which API serves the model; anything else goes to Hugging Face."""
    direct = {"openai": agent.OpenAIModel, "anthropic": agent.AnthropicModel}
    model, _, api = name.rpartition(":")
    return direct[api](model) if api in direct else agent.HuggingFaceModel(name)


def repair(args: argparse.Namespace) -> None:
    searches = [False] if args.no_search else [True, False]
    exa = Exa() if True in searches else None

    def make_env(search: bool) -> RepairEnv:
        return RepairEnv(
            lambda: sandbox.E2BSandbox(args.template),
            exa if search else None,
            args.max_steps,
            args.max_searches,
        )

    models = {name: chat_model(name) for name in args.models}
    todo = records.read(args.tasks or args.dir / "tasks.jsonl")
    agent.run_repairs(
        todo[: args.limit],
        [(models[name], name, search) for name in args.models for search in searches],
        args.dir / "episodes.jsonl",
        make_env,
        agent.Budget(args.max_model_usd, args.max_search_usd, args.max_sandbox_usd),
        concurrency=args.concurrency,
        run=args.run,
    )
    # A directory of repeated runs has several episodes per task, so it has its own report.
    if args.run is None:
        write_repair_report(args.dir)


def run_baselines(args: argparse.Namespace) -> None:
    args.dir.mkdir(parents=True, exist_ok=True)
    if not args.report_only:
        if not (args.dir / "plan.jsonl").exists():
            tasks = records.read(args.base / "tasks.jsonl")
            dates = baselines.published_dates(args.base.parent)
            for item in baselines.plan(tasks, dates):
                records.append(args.dir / "plan.jsonl", item)
        factory = functools.partial(sandbox.E2BSandbox, args.template)
        try:
            baselines.run(args.dir, factory, args.concurrency)
        finally:
            sandbox.kill_all()
    if args.collect:
        repeats.collect(args.base, args.dir)
    print(baselines.write_report(args.base, args.dir))


def summarise_repeats(args: argparse.Namespace) -> None:
    if args.collect:
        repeats.collect(args.base, args.dir)
    print(repeats.write_report(args.base, args.dir))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="repairgym", epilog=KEYS_HINT)
    commands = parser.add_subparsers(required=True)

    def command(name: str, function, help_text: str, run_dir: bool = True):
        sub = commands.add_parser(name, help=help_text)
        sub.set_defaults(function=function)
        if run_dir:
            sub.add_argument("--dir", type=Path, required=True, help="run directory")
        return sub

    sub = command("template", lambda args: sandbox.build_template(args.template), "build", False)
    sub.add_argument("--template", default=sandbox.TEMPLATE)

    sub = command("collect", collect, "sample papers from a submission window")
    sub.add_argument("--start", type=date.fromisoformat, required=True)
    sub.add_argument("--end", type=date.fromisoformat, required=True)
    sub.add_argument("--count", type=int, default=500)
    sub.add_argument("--seed", type=int, default=0)

    sub = command("collect-popular", collect_popular, "take the most upvoted papers of each month")
    sub.add_argument("--months", nargs="+", required=True, metavar="YYYY-MM")
    sub.add_argument("--per-month", type=int, default=35)
    sub.add_argument("--seed", type=int, default=0)

    sub = command("compare", compare, "put several run directories side by side", False)
    sub.add_argument("dirs", nargs="+", type=Path)
    sub.add_argument("--out", type=Path, required=True)

    sub = command("charts", draw, "draw the README charts from the result files", False)
    sub.add_argument("--results", type=Path, default=Path("results"))
    sub.add_argument("--out", type=Path, default=Path("results/charts"))

    sub = command("resolve", resolve, "find and verify code repositories")
    sub.add_argument("--max-repos", type=int, help="stop once this many are verified")
    sub.add_argument("--max-papers", type=int, help="stop once this many are looked up")

    sub = command("audit", run_audit, "install and import each repository in a sandbox")
    sub.add_argument("--concurrency", type=int, default=audit.DEFAULT_CONCURRENCY)
    sub.add_argument("--limit", type=int)
    sub.add_argument("--template", default=sandbox.TEMPLATE)

    command("report", write_report, "write report.md")

    sub = command("tasks", select_tasks, "choose failures that a recipe might fix")
    sub.add_argument("sources", nargs="+", type=Path, help="audited run directories")
    sub.add_argument("--count", type=int, default=50)
    sub.add_argument("--seed", type=int, default=0)
    sub.add_argument("--template", default=sandbox.TEMPLATE)

    sub = command("regrade", regrade, "grade the passing recipes again")
    sub.add_argument("--concurrency", type=int, default=audit.DEFAULT_CONCURRENCY)
    sub.add_argument("--template", default=sandbox.TEMPLATE)

    sub = command("grade", strict_grades, "grade the passing episodes more strictly, offline")
    sub.add_argument(
        "--collect", action="store_true", help="fetch the evidence again (needs the network)"
    )

    sub = command("repeats", summarise_repeats, "mean and range over repeated runs, offline")
    sub.add_argument("--base", type=Path, default=Path("results/repair"), help="the first run")
    sub.add_argument(
        "--collect", action="store_true", help="fetch the evidence again (needs the network)"
    )

    sub = command("baselines", run_baselines, "repair the tasks by fixed scripts, with no model")
    sub.add_argument("--base", type=Path, default=Path("results/repair"), help="the tasks")
    sub.add_argument("--concurrency", type=int, default=audit.DEFAULT_CONCURRENCY)
    sub.add_argument("--template", default=sandbox.TEMPLATE)
    sub.add_argument(
        "--collect", action="store_true", help="fetch the evidence again (needs the network)"
    )
    sub.add_argument("--report-only", action="store_true", help="grade nothing, offline")

    sub = command("site", build_site, "write the static results site")
    sub.add_argument("--out", type=Path, default=Path("docs"))
    sub.add_argument("--repeats", type=Path, default=Path("results/repeats"))

    sub = command("repair", repair, "let models repair the tasks, with and without search")
    sub.add_argument(
        "--models",
        nargs="+",
        required=True,
        help="Hugging Face ids, optionally :provider; or a model id with :openai or :anthropic",
    )
    sub.add_argument("--limit", type=int, help="only the first tasks")
    sub.add_argument("--no-search", action="store_true", help="skip the arm with search")
    sub.add_argument("--run", type=int, help="number of this repeat, for `repeats`")
    sub.add_argument("--tasks", type=Path, help="tasks file, if not in the run directory")
    sub.add_argument("--max-steps", type=int, default=MAX_STEPS)
    sub.add_argument("--max-searches", type=int, default=MAX_SEARCHES)
    sub.add_argument("--concurrency", type=int, default=audit.DEFAULT_CONCURRENCY)
    sub.add_argument("--max-model-usd", type=float, required=True)
    sub.add_argument("--max-search-usd", type=float, default=3)
    sub.add_argument("--max-sandbox-usd", type=float, required=True)
    sub.add_argument("--template", default=sandbox.TEMPLATE)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.function(args)
