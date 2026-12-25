"""Turn the result files into counts with 95% confidence intervals."""

from collections import Counter

# E2B list prices in USD per second, used only to estimate cost.
USD_PER_CPU_SECOND = 0.000014
USD_PER_GIB_SECOND = 0.0000045


def wilson(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a proportion."""
    if total == 0:
        return 0.0, 1.0
    p = successes / total
    denominator = 1 + z**2 / total
    center = (p + z**2 / (2 * total)) / denominator
    margin = z * ((p * (1 - p) + z**2 / (4 * total)) / total) ** 0.5 / denominator
    return max(0.0, center - margin), min(1.0, center + margin)


def proportion(successes: int, total: int) -> str:
    if total == 0:
        return "0/0"
    low, high = wilson(successes, total)
    return f"{successes}/{total} = {successes / total:.0%} (95% CI {low:.0%} to {high:.0%})"


def table(header: list[str], rows: list[list]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(str(cell) for cell in line) + " |" for line in lines)


def latest(results: list[dict]) -> list[dict]:
    """The last result of each repository, leaving out infrastructure errors."""
    by_repo = {r["repo_url"].lower(): r for r in results if r["outcome"] != "infra_error"}
    return list(by_repo.values())


def audit_report(papers: list[dict], repos: list[dict], results: list[dict]) -> str:
    verified = [r for r in repos if r["repo_url"]]
    final = latest(results)
    outcomes = Counter(r["outcome"] for r in final)
    with_deps = sum(outcomes[o] for o in ("imports", "deps_installed", "import_failed"))
    checked = outcomes["imports"] + outcomes["import_failed"]
    sources = Counter(r["source"] for r in verified)
    parts = [
        "# Audit report",
        f"Papers sampled: {len(papers)}. Papers looked up so far: {len(repos)}.",
        "## Repositories",
        f"- Verified repository found: {proportion(len(verified), len(repos))}\n"
        f"- Found through an author link: {sources['abstract']}, "
        f"through search: {sources['search']}\n"
        f"- Papers with candidates but none verified: "
        f"{sum(not r['repo_url'] and bool(r['rejected']) for r in repos)}",
        "## Install and import",
        f"Repositories audited: {len(final)}.",
        f"- Dependencies installed: {proportion(with_deps, len(final))}\n"
        f"- Package imports, among repositories with a package to import: "
        f"{proportion(outcomes['imports'], checked)}",
        table(
            ["Outcome", "Repositories", "Share (95% CI)"],
            [
                [name, count, proportion(count, len(final))]
                for name, count in outcomes.most_common()
            ],
        ),
    ]
    reasons = Counter(
        (r["outcome"], r["reason"])
        for r in final
        if r["outcome"].endswith("_failed") and r["reason"]
    )
    if reasons:
        parts += [
            "## Failure reasons",
            table(
                ["Outcome", "Reason", "Repositories"],
                [[outcome, reason, count] for (outcome, reason), count in reasons.most_common()],
            ),
        ]
    errors = sum(r["outcome"] == "infra_error" for r in results)
    seconds = sum(r["seconds"] for r in results)
    if results:
        cpus, gib = 2, 4
        cost = seconds * (cpus * USD_PER_CPU_SECOND + gib * USD_PER_GIB_SECOND)
        parts += [
            "## Run",
            f"- Sandbox time: {seconds / 60:.1f} minutes, mean {seconds / len(results):.0f} s "
            f"per attempt, about ${cost:.2f} at list price for {cpus} vCPU and {gib} GiB\n"
            f"- Attempts lost to infrastructure errors: {errors}",
        ]
    return "\n\n".join(parts) + "\n"


def measures(repos: list[dict], results: list[dict]) -> dict[str, tuple[int, int]]:
    """The proportions that are compared between cohorts, as (successes, total)."""
    final = latest(results)
    outcomes = Counter(r["outcome"] for r in final)
    packages = outcomes["imports"] + outcomes["import_failed"]
    installable = len(final) - outcomes["no_install_file"] - outcomes["conda_only"]
    installed = outcomes["imports"] + outcomes["import_failed"] + outcomes["deps_installed"]
    return {
        "Verified repository found": (sum(bool(r["repo_url"]) for r in repos), len(repos)),
        "No install file": (outcomes["no_install_file"], len(final)),
        "Dependencies installed": (installed, len(final)),
        "Dependencies installed, given an install file": (installed, installable),
        "Package imports, given a package": (outcomes["imports"], packages),
    }


def author_linked(repos: list[dict], results: list[dict]) -> list[dict]:
    """Results for repositories the authors linked themselves, the most reliable matches."""
    linked = {r["repo_url"].lower() for r in repos if r["source"] == "abstract"}
    return [r for r in results if r["repo_url"].lower() in linked]


def separated(names: list[str], values: list[dict]) -> str:
    """Pairs of cohorts whose intervals do not overlap."""
    lines = []
    for measure in values[0]:
        for i, first in enumerate(names):
            for j in range(i + 1, len(names)):
                low_a, high_a = wilson(*values[i][measure])
                low_b, high_b = wilson(*values[j][measure])
                if high_a < low_b or high_b < low_a:
                    lines.append(f"- {measure}: {first} and {names[j]}")
    return "\n".join(lines) or "None."


def cohort_report(cohorts: list[tuple[str, str, list[dict], list[dict]]]) -> str:
    """Cohorts are (name, selection rule, repos, results). They are never pooled."""
    names = [name for name, *_ in cohorts]
    everything = [measures(repos, results) for _, _, repos, results in cohorts]
    linked = [measures(repos, author_linked(repos, results)) for _, _, repos, results in cohorts]
    for values in linked:
        del values["Verified repository found"]
    parts = [
        "# Cohort comparison",
        "\n".join(f"- **{name}**: {rule}" for name, rule, *_ in cohorts),
        "Proportions with 95% Wilson intervals. Under each table are the pairs whose intervals "
        "do not overlap; every other difference is within the uncertainty. No correction is made "
        "for the number of comparisons.",
    ]
    for title, values in (
        ("All verified repositories", everything),
        ("Only repositories linked by the authors", linked),
    ):
        parts += [
            f"## {title}",
            table(
                ["Measure", *names],
                [[m, *(proportion(*v[m]) for v in values)] for m in values[0]],
            ),
            separated(names, values),
        ]
    return "\n\n".join(parts) + "\n"


def repair_report(episodes: list[dict]) -> str:
    """Success with and without search, over the tasks both arms attempted."""
    finished = [e for e in episodes if e["error"] is None]
    parts = ["# Repair report"]
    for model in sorted({e["model"] for e in finished}):
        arms = {
            search: {
                e["repo_url"]: e["reward"] > 0
                for e in finished
                if e["model"] == model and e["search"] is search
            }
            for search in (True, False)
        }
        rows = [
            [label, proportion(sum(arms[search].values()), len(arms[search]))]
            for label, search in (("with search", True), ("without search", False))
        ]
        both = arms[True].keys() & arms[False].keys()
        only_with = sum(arms[True][t] and not arms[False][t] for t in both)
        only_without = sum(arms[False][t] and not arms[True][t] for t in both)
        parts += [
            f"## {model}",
            table(["Arm", "Repaired (95% CI)"], rows),
            f"Paired tasks: {len(both)}. Repaired only with search: {only_with}; "
            f"only without: {only_without}.",
        ]
    return "\n\n".join(parts) + "\n"
