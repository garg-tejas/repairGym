"""Command line entry point. Each stage reads and appends files in one run directory."""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import httpx

from repairgym import agent, audit, papers, records, report, repos, sandbox
from repairgym.env import MAX_STEPS, RepairEnv
from repairgym.exa import Exa

KEYS_HINT = "Keys are read from E2B_API_KEY, EXA_API_KEY and, for repair, HF_TOKEN."


def new_papers_file(run_dir: Path) -> Path:
    path = run_dir / "papers.jsonl"
    if path.exists():
        sys.exit(f"{path} already exists; use a new --dir to draw another sample")
    return path


def save_selection(path: Path, chosen: list[dict], rule: str) -> None:
    for paper in chosen:
        records.append(path, paper)
    (path.parent / "selection.json").write_text(json.dumps({"rule": rule}) + "\n")


def collect(args: argparse.Namespace) -> None:
    path = new_papers_file(args.dir)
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
    path = new_papers_file(args.dir)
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
    episodes = records.read(args.dir / "episodes.jsonl")
    if episodes:
        text += "\n" + report.repair_report(episodes)
    (args.dir / "report.md").write_text(text)
    print(text)


def repair(args: argparse.Namespace) -> None:
    search = Exa() if args.search else None

    def make_env() -> RepairEnv:
        return RepairEnv(lambda: sandbox.E2BSandbox(args.template), search, args.max_steps)

    try:
        agent.run_repairs(
            report.latest(records.read(args.dir / "audit.jsonl")),
            args.dir / "episodes.jsonl",
            make_env,
            agent.HuggingFaceModel(args.model),
            args.model,
            limit=args.limit,
        )
    finally:
        sandbox.kill_all()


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

    sub = command("resolve", resolve, "find and verify code repositories")
    sub.add_argument("--max-repos", type=int, help="stop once this many are verified")
    sub.add_argument("--max-papers", type=int, help="stop once this many are looked up")

    sub = command("audit", run_audit, "install and import each repository in a sandbox")
    sub.add_argument("--concurrency", type=int, default=audit.DEFAULT_CONCURRENCY)
    sub.add_argument("--limit", type=int)
    sub.add_argument("--template", default=sandbox.TEMPLATE)

    command("report", write_report, "write report.md")

    sub = command("repair", repair, "let a model try to repair the failures")
    sub.add_argument("--model", required=True, help="model id on Hugging Face Inference Providers")
    sub.add_argument("--search", action=argparse.BooleanOptionalAction, required=True)
    sub.add_argument("--max-steps", type=int, default=MAX_STEPS)
    sub.add_argument("--limit", type=int)
    sub.add_argument("--template", default=sandbox.TEMPLATE)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.function(args)
