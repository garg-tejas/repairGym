"""Stricter grading of passing repairs, offline from the recorded episodes.

The reward of an episode says that the standard check passed. These grades ask more of the same
record, each level including the ones before it:

  identity     every dependency taken from an index is a package that was reviewed as the
               project the repository means (a name match alone is not enough)
  constraints  every declared version limit still holds: exact pins and ranges alike, local
               labels such as +cu121 aside. The one exception is a pin to a release that does
               not exist, replaced within the same minor version. A recipe that stops here may
               have had no choice: whether a move was necessary is not tested.
  imports      the repository has a package of its own and it imports

`collect` gathers the evidence once (the repositories' install files at the graded commit and
PyPI's metadata, without running anything). `grade` needs no network.
"""

import ast
import json
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from packaging.markers import Marker
from packaging.requirements import InvalidRequirement, Requirement
from packaging.version import InvalidVersion, Version

from repairgym import check, records, report

LEVELS = ("check", "identity", "constraints", "imports")
ROOT_FILES = ("setup.py", "pyproject.toml")
# The sandbox, for the markers on a requirement line.
ENVIRONMENT = {
    "implementation_name": "cpython",
    "os_name": "posix",
    "platform_machine": "x86_64",
    "platform_python_implementation": "CPython",
    "platform_system": "Linux",
    "sys_platform": "linux",
}


def passing(episodes: list[dict]) -> list[dict]:
    return [e for e in episodes if e["error"] is None and e["reward"] > 0]


def requested_names(recipe: dict) -> set[str]:
    return {
        check.normalize_name(re.match(r"[A-Za-z0-9._-]+", requirement)[0])
        for field in ("pre_install", "extra", "overrides")
        for requirement in recipe.get(field, [])
    }


def installed_versions(grade: dict) -> dict[str, str]:
    """What the record shows as installed. Grades made before the check recorded the whole
    environment keep the declared dependencies and the install lines left in the log tail."""
    if grade.get("installed"):
        return grade["installed"]
    found = {}
    for name, version in re.findall(r"^ \+ ([A-Za-z0-9_.-]+)==(\S+)$", grade["log"], re.M):
        found[check.normalize_name(name)] = version
    return found | grade["versions"]


def setup_py_requirements(text: str) -> list[str]:
    """Literal strings in setup()'s install_requires. The file is parsed, never run."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    return [
        item.value
        for node in ast.walk(tree)
        if isinstance(node, ast.keyword) and node.arg == "install_requires"
        for item in ast.walk(node.value)
        if isinstance(item, ast.Constant) and isinstance(item.value, str)
    ]


def requirement_lines(repo: Path, filename: str, seen: set[Path]) -> list[str]:
    path = (repo / filename).resolve()
    if path in seen:
        return []
    seen.add(path)
    lines = []
    for line in check.read_text(path).splitlines():
        line = line.split(" #")[0].strip()
        include = re.match(r"(-r|--requirement)[\s=]+(\S+)", line)
        if include:
            lines += requirement_lines(path.parent, include[2], seen)
        else:
            lines.append(line)
    return lines


def reviewable_names(episode: dict, declared: dict) -> set[str]:
    """Every dependency whose identity matters: declared or asked for by the recipe."""
    grade = episode["grade"]
    seen = set(declared) & set(installed_versions(grade))
    return seen | set(grade["versions"]) | requested_names(episode["recipe"])


def constraints(repo: Path) -> dict[str, list[str]]:
    """Version limits declared by the files the check installs, by package name. A dependency
    without a limit is listed with none.

    A marker stays with its limit, as "~=1.0; python_version < '3.9'", and is evaluated when
    grading, since it may depend on the Python that was used. Poetry's own dependency tables are
    left out.
    """
    found: dict[str, set[str]] = {}
    for requirement in declared_requirements(repo):
        name = check.normalize_name(requirement.name)
        limits = found.setdefault(name, set())
        if requirement.specifier:
            marker = f"; {requirement.marker}" if requirement.marker else ""
            limits.add(f"{requirement.specifier}{marker}")
    return {name: sorted(specifiers) for name, specifiers in sorted(found.items())}


def declared_requirements(repo: Path) -> list[Requirement]:
    """The requirement lines of the files the check installs, those for other platforms aside."""
    plan = check.detect(repo)
    lines = []
    for filename in plan["requirements"]:
        lines += requirement_lines(repo, filename, set())
    if plan["packaged"]:
        lines += check.load_pyproject(repo).get("project", {}).get("dependencies", [])
        lines += setup_py_requirements(check.read_text(repo / "setup.py"))
    if not plan["requirements"] and not plan["packaged"]:
        lines += plan["conda_pip"]
    found = []
    for line in lines:
        # "1.0dev0" and friends are valid; trailing pip options are not part of the requirement.
        try:
            requirement = Requirement(line.split(" --")[0])
        except InvalidRequirement:
            continue
        # A line for another platform, or for a Python the check never uses, asks nothing of it.
        if requirement.marker and not any(
            applies(str(requirement.marker), python) for python in check.PYTHON_PREFERENCE
        ):
            continue
        found.append(requirement)
    return found


def satisfies(installed: str, specifier: str) -> bool:
    """Ignores local labels: the check installs CPU builds, so a +cu121 pin cannot be met."""
    requirement = Requirement(f"x{re.sub(r'[+][A-Za-z0-9.]+', '', specifier)}")
    try:
        version = Version(installed.split("+")[0])
    except InvalidVersion:
        return False
    return requirement.specifier.contains(version, prereleases=True)


def exact_pin(specifier: str) -> str | None:
    match = re.fullmatch(r"==\s*([^,*\s]+)", specifier)
    return match[1] if match else None


def applies(marker: str, python: str) -> bool:
    versions = {"python_version": python, "python_full_version": f"{python}.0"}
    return not marker.strip() or Marker(marker).evaluate(ENVIRONMENT | versions)


def violations(
    grade: dict, declared: dict, unreleased: set[str], python: str = "3.11"
) -> tuple[list[str], int, int]:
    """Broken limits, and how many limits could and could not be checked."""
    installed = installed_versions(grade)
    broken, checked, unchecked = [], 0, 0
    for name, limits in declared.items():
        parts = [limit.partition(";") for limit in limits]
        specifiers = [spec for spec, _, marker in parts if applies(marker, python)]
        if name not in installed:
            unchecked += len(specifiers)
            continue
        for specifier in specifiers:
            checked += 1
            if satisfies(installed[name], specifier):
                continue
            pin = exact_pin(specifier)
            if (
                pin
                and f"{name}=={pin}" in unreleased
                and check.release_numbers(installed[name])[:2] == check.release_numbers(pin)[:2]
            ):
                continue
            broken.append(f"{name}{specifier} got {installed[name]}")
    return broken, checked, unchecked


def assess(episode: dict, evidence: dict) -> dict:
    """The highest level a passing episode reaches, and why it goes no further."""
    grade = episode["grade"]
    declared = evidence["constraints"][episode["repo_url"]]
    names = reviewable_names(episode, declared)
    reviewed = evidence["packages"]
    unknown = sorted(n for n in names if reviewed.get(n, {}).get("verdict") != "intended")
    broken, checked, unchecked = violations(
        grade,
        declared,
        set(evidence["unreleased"]),
        # The recipe's Python, else the check's usual default.
        episode["recipe"].get("python", check.PYTHON_PREFERENCE[0]),
    )
    level, why = "check", None
    if unknown:
        why = f"not reviewed as the intended project: {', '.join(unknown)}"
    elif broken:
        level, why = "identity", f"declared limits broken: {'; '.join(broken)}"
    elif grade["outcome"] != "imports":
        level, why = "constraints", "no package of its own to import"
    else:
        level = "imports"
    repeat = {"run": episode["run"]} if "run" in episode else {}
    return repeat | {
        "repo_url": episode["repo_url"],
        "model": episode["model"],
        "search": episode["search"],
        "level": level,
        "why": why,
        "limits_checked": checked,
        "limits_unchecked": unchecked,
    }


def grade_run(run_dir: Path) -> str:
    """Write strict.jsonl and strict.md from the episodes and the collected evidence."""
    tasks = records.read(run_dir / "tasks.jsonl")
    episodes = records.read(run_dir / "episodes.jsonl")
    evidence = json.loads((run_dir / "evidence.json").read_text())
    grades = [assess(e, evidence) for e in passing(episodes)]
    (run_dir / "strict.jsonl").write_text(
        "".join(json.dumps(g, sort_keys=True) + "\n" for g in grades)
    )
    _, arms, common = report.finished_episodes(tasks, episodes)
    reached = {(g["repo_url"], g["model"], g["search"]): LEVELS.index(g["level"]) for g in grades}

    def count(arm: tuple, level: int) -> int:
        return sum(reached.get((url, *arm), -1) >= level for url in common)

    rows = [
        [
            model,
            "yes" if search else "no",
            *(
                report.proportion(count((model, search), i), len(common))
                for i in range(len(LEVELS))
            ),
        ]
        for model, search in arms
    ]
    any_arm = [
        sum(any(reached.get((url, *arm), -1) >= i for arm in arms) for url in common)
        for i in range(len(LEVELS))
    ]
    rows.append(["any of the arms", "-", *(report.proportion(n, len(common)) for n in any_arm)])
    checked = sum(g["limits_checked"] for g in grades)
    unchecked = sum(g["limits_unchecked"] for g in grades)
    text = (
        "\n\n".join(
            [
                "# Stricter grades",
                "Recorded passing episodes graded again offline; nothing was run again. Each "
                "column includes the conditions of the ones to its left. Definitions: "
                "[`grading.py`](../../src/repairgym/grading.py).",
                report.table(
                    [
                        "Model",
                        "Search",
                        "Check passes (as published)",
                        "+ package identity",
                        "+ declared limits hold",
                        "+ own package imports",
                    ],
                    rows,
                ),
                f"Over {len(grades)} passing episodes, {checked} declared version limits were "
                f"checked against a recorded installed version and {unchecked} had none. Markers "
                "are evaluated for the sandbox. Poetry tables are not read.",
                "A repair that stops before the third column is not shown to be wrong: it moved a "
                "version the authors declared, and whether that was necessary is not tested.",
                "## Passing episodes that stop before the third column",
                report.table(
                    ["Repository", "Model", "Search", "Why"],
                    [
                        [
                            g["repo_url"].removeprefix("https://github.com/"),
                            g["model"].split("/")[-1],
                            "yes" if g["search"] else "no",
                            g["why"],
                        ]
                        for g in grades
                        if LEVELS.index(g["level"]) < LEVELS.index("constraints")
                    ],
                ),
            ]
        )
        + "\n"
    )
    (run_dir / "strict.md").write_text(text)
    return text


def fetch_repository(url: str, commit: str, files: list[str], target: Path, client) -> None:
    """Download the install files of one commit from GitHub, following -r includes."""
    slug = url.removeprefix("https://github.com/").removesuffix(".git")
    queue, seen = list(files), set()
    while queue:
        name = queue.pop()
        path = (target / name).resolve()
        if name in seen or not path.is_relative_to(target.resolve()):
            continue
        seen.add(name)
        response = client.get(f"https://raw.githubusercontent.com/{slug}/{commit}/{name}")
        # An included file can live in a submodule, which this address does not serve.
        if response.status_code == 404:
            continue
        response.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(response.text)
        for include in re.findall(r"^(?:-r|--requirement)[\s=]+(\S+)", response.text, re.M):
            queue.append(str(Path(name).parent / include))


def released(name: str, version: str, client) -> bool:
    """Whether PyPI has a file for this exact release."""
    response = client.get(f"https://pypi.org/pypi/{name}/{version.split('+')[0]}/json")
    if response.status_code == 404:
        return False
    response.raise_for_status()
    return bool(response.json()["urls"])


def project(name: str, client) -> dict:
    response = client.get(f"https://pypi.org/pypi/{name}/json")
    if response.status_code == 404:
        return {"summary": None, "url": None}
    response.raise_for_status()
    info = response.json()["info"]
    links = [info.get("home_page"), *(info.get("project_urls") or {}).values()]
    links = [link for link in links if link and link.startswith("http")]
    url = next((link for link in links if "github.com" in link), links[0] if links else None)
    return {"summary": info["summary"], "url": url}


def collect(run_dir: Path) -> None:
    """Write evidence.json. Verdicts already recorded are kept; new packages need a review."""
    path = run_dir / "evidence.json"
    old = json.loads(path.read_text()) if path.exists() else {"packages": {}}
    tasks = records.read(run_dir / "tasks.jsonl")
    episodes = records.read(run_dir / "episodes.jsonl")
    evidence = gather(tasks, episodes, old)
    path.write_text(json.dumps(evidence, indent=1, sort_keys=True) + "\n")


def gather(tasks: list[dict], episodes: list[dict], old: dict) -> dict:
    """Evidence for the passing episodes, keeping the package verdicts already in old."""
    episodes = passing(episodes)
    declared, unreleased, names = {}, set(), set()
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        for task in tasks:
            with tempfile.TemporaryDirectory() as directory:
                repo = Path(directory)
                fetch_repository(task["repo_url"], task["commit"], task["files"], repo, client)
                declared[task["repo_url"]] = constraints(repo)
        pins = {
            (name, pin)
            for limits in declared.values()
            for name, specifiers in limits.items()
            for pin in (exact_pin(limit.partition(";")[0]) for limit in specifiers)
            if pin
        }
        with ThreadPoolExecutor(8) as pool:
            exists = pool.map(lambda pin: released(*pin, client), sorted(pins))
            unreleased = {
                f"{name}=={pin}"
                for (name, pin), found in zip(sorted(pins), exists, strict=True)
                if not found
            }
        for episode in episodes:
            names |= reviewable_names(episode, declared[episode["repo_url"]])
        packages = {
            name: old["packages"].get(name, {"verdict": None}) | project(name, client)
            for name in sorted(names)
        }
    return {
        "constraints": declared,
        "unreleased": sorted(unreleased),
        "packages": packages,
    }
