"""Run the check on every resolved repository, a few sandboxes at a time."""

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from repairgym import records, sandbox

# The E2B free plan allows 10 concurrent sandboxes.
DEFAULT_CONCURRENCY = 8


def pending(repos: list[dict], results: list[dict]) -> list[dict]:
    """One entry per repository that has no result yet. Infrastructure errors are retried."""
    done = {r["repo_url"].lower() for r in results if r["outcome"] != "infra_error"}
    queue = {}
    for repo in repos:
        if repo["repo_url"] and repo["repo_url"].lower() not in done:
            queue.setdefault(repo["repo_url"].lower(), repo)
    return list(queue.values())


def audit_one(repo: dict, factory: sandbox.Factory) -> dict:
    record = {"arxiv_id": repo["arxiv_id"], "repo_url": repo["repo_url"]}
    started = time.monotonic()
    try:
        with sandbox.opened(factory) as box:
            record |= sandbox.run_check(box, {"repo_url": repo["repo_url"]})
    except Exception as error:
        # Sandbox or API trouble says nothing about the repository, so it is not a result.
        record |= {"outcome": "infra_error", "reason": f"{type(error).__name__}: {error}"}
    record["seconds"] = round(time.monotonic() - started, 1)
    return record


def run_audit(
    repos: list[dict],
    results_path: Path,
    factory: sandbox.Factory,
    concurrency: int = DEFAULT_CONCURRENCY,
    limit: int | None = None,
    log: Callable[[str], None] = print,
) -> None:
    queue = pending(repos, records.read(results_path))[:limit]
    pool = ThreadPoolExecutor(max_workers=concurrency)
    try:
        futures = [pool.submit(audit_one, repo, factory) for repo in queue]
        for number, future in enumerate(as_completed(futures), 1):
            record = future.result()
            records.append(results_path, record)
            log(
                f"[{number}/{len(queue)}] {record['outcome']} {record.get('reason') or ''} "
                f"{record['repo_url']} ({record['seconds']}s)"
            )
    except BaseException:
        pool.shutdown(wait=False, cancel_futures=True)
        sandbox.kill_all()
        raise
    pool.shutdown()
