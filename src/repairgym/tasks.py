"""Choose repair tasks from audit results, leaving out failures that no recipe could fix."""

import random
import re
from collections import Counter

from repairgym.env import REPAIRABLE

# A recipe changes versions and adds packages; these need a change to the repository or a GPU.
UNFIXABLE_REASONS = {
    "needs_gpu": "needs a GPU",
    "invalid_metadata": "an install file in the repository cannot be parsed",
    "package_layout": "the repository's package layout is rejected by the build",
    "resolved_elsewhere": "a dependency shadows the repository's own module",
}
BROKEN_REPOSITORY = re.compile(
    "|".join(
        [
            r"No such file or directory: '/tmp/repairgym/repo/",
            r"failed to read from file `/tmp/repairgym/repo",
            r"does not appear to be a Python project",
            r"No file/folder found for package",
            r"references a workspace",
            r"The Poetry configuration is invalid",
        ]
    )
)


def why_unfixable(record: dict) -> str | None:
    if record["reason"] in UNFIXABLE_REASONS:
        return UNFIXABLE_REASONS[record["reason"]]
    if BROKEN_REPOSITORY.search(record["log"]):
        return "the repository lacks files or has broken packaging metadata"
    missing = re.findall(r"No module named '(\w+)\.", record["log"])
    if record["outcome"] == "import_failed" and set(missing) & set(record["modules"]):
        return "the repository imports a module of its own that it does not ship"
    return None


def eligible(results: list[dict]) -> tuple[list[dict], Counter]:
    """Failures a recipe might fix, one per repository, and why the others were left out."""
    failed = {r["repo_url"].lower(): r for r in results if r["outcome"] in REPAIRABLE}
    kept, excluded = [], Counter()
    for url in sorted(failed):
        why = why_unfixable(failed[url])
        if why:
            excluded[why] += 1
        else:
            kept.append(failed[url])
    return kept, excluded


def shuffled(records: list[dict], seed: int) -> list[dict]:
    return random.Random(seed).sample(records, len(records))
