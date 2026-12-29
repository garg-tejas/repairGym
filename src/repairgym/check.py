"""The install and import check. It runs inside a sandbox and uses only the standard library.

Usage: python3 check.py SPEC.json
The spec holds "repo_url" and optionally "commit", "recipe", "workdir" and "exclude_newer", a
time after which uploaded packages are ignored. A recipe cannot set the last.
The last line of standard output is the result as JSON.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
import urllib.error
import urllib.request
from pathlib import Path

RESULT_MARKER = "REPAIRGYM_RESULT "
# The first of these that a project's requires-python allows is used.
PYTHON_PREFERENCE = ("3.11", "3.12", "3.10", "3.13", "3.9", "3.14", "3.8")
# uv has no builds of anything older, so an older pin gets this one.
OLDEST_PYTHON = "3.8"
# The PyTorch index gives every file older than this the day it began recording upload times, so
# an install limited to an earlier date has to take PyTorch from PyPI.
PYTORCH_INDEX_DATED_FROM = "2023-10-07"
# uv is stricter than pip about a few things. When the log shows one, install once more without it.
# Its CPU backend takes PyTorch packages from the PyTorch index alone, which cannot serve some
# xformers releases or any CUDA pin.
CPU_BACKEND_FAILURE = re.compile(r"whl/xformers|version of xformers|version of \S+\+cu\d+")
UV_ONLY_FAILURES = (
    ("Required uv version", "--no-config"),
    ("tool.uv.sources", "--no-sources"),
)
CLONE_TIMEOUT = 300
INSTALL_TIMEOUT = 900
IMPORT_TIMEOUT = 300
LOG_CHARS = 8000

NOT_PACKAGES = {
    "test", "tests", "testing", "doc", "docs", "example", "examples", "script", "scripts",
    "benchmark", "benchmarks", "experiment", "experiments", "build", "dist", "demo", "demos",
    "notebooks", "third_party", "thirdparty", "external",
}  # fmt: skip

# PyPI projects that are not what research code means by the name. A dependency's name alone
# cannot tell them apart, and an unpinned one would otherwise pass.
UNRELATED_PROJECTS = {
    "apex": "a Pyramid web toolkit, not NVIDIA Apex",
    "clip": "a clipboard manager, not OpenAI CLIP",
    "emd": "empirical mode decomposition, not an earth mover's distance extension",
    "models": "a database schema library",
    "pymo": "MongoDB instrumentation, not the motion capture library",
    "sam": "time series anomaly detection, not Segment Anything",
    "utils": "an unrelated grab bag",
}
# Releases with nothing in them, published under the name of a library that is served elsewhere.
PLACEHOLDERS = {
    ("cuml-cu11", "0.0.1"): "an empty example package, since yanked, not RAPIDS cuML",
}
# "name==version" at the start of a requirements line or of a quoted string.
EXACT_PIN = re.compile(
    r"""(?:^|["'])[ \t-]*([A-Za-z0-9_.-]+)(?:\[[^\]\n]*\])?[ \t]*==[ \t]*([0-9][^\s;,#"'*]*)""",
    re.MULTILINE,
)

# The first matching pattern wins, so specific causes come before generic ones.
FAILURE_REASONS = [
    ("out_of_disk", r"No space left on device"),
    ("out_of_memory", r"MemoryError|Cannot allocate memory|signal: 9|SIGKILL|\bKilled\b"),
    ("resolved_elsewhere", r"resolved outside the repository"),
    ("needs_gpu", r"CUDA_HOME|not compiled with CUDA|nvcc was not found|No CUDA GPUs"
     r"|libcuda|NVIDIA driver"),
    ("system_library", r"fatal error: \S+: No such file|pg_config|command '(gcc|g\+\+|cc)' failed"
     r"|(gcc|g\+\+|cmake|nvcc|cargo|make)('|`)?:? (command )?not found"
     r"|can't find Rust compiler|cargo is required"
     r"|No such file or directory: '(gcc|g\+\+|cmake|make|nvcc)'"),
    ("missing_module", r"ModuleNotFoundError: No module named"),
    ("git_or_url_dependency", r"Git operation failed|Failed to clone|HTTP status client error"),
    ("python_version", r"requires(-| )[Pp]ython|Requires-Python|does not satisfy Python"
     r"|current Python version|no wheels with a matching Python"),
    ("version_not_found", r"there (is|are) no versions? of|was not found in the package registry"
     r"|no versions of|has no wheels? (with a matching|for the current)"),
    ("resolution_conflict", r"No solution found when resolving"),
    ("package_layout", r"Multiple top-level"),
    ("build_failure", r"Failed to (build|download and build)|[Bb]uild backend"),
    ("invalid_metadata", r"Failed to parse|Couldn't parse requirement|Unexpected '.*', expected"
     r"|not a valid|does not appear to be a Python project"),
    ("network", r"error sending request|[Cc]onnection (reset|refused|timed out)"),
]  # fmt: skip

REQUIREMENT = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9._,-]+\])?"
    r"(\s*(==|>=|<=|~=|!=|<|>)\s*[A-Za-z0-9.*+!_-]+"
    r"(\s*,\s*(==|>=|<=|~=|!=|<|>)\s*[A-Za-z0-9.*+!_-]+)*)?$"
)
# apt-get treats a trailing "-" as a removal, so a name must end in a letter, digit or "+".
APT_NAME = re.compile(r"^[a-z0-9][a-z0-9+.-]*[a-z0-9+]$")
PYTHON_VERSION = re.compile(r"^3\.\d{1,2}$")
RECIPE_LISTS = ("apt", "pre_install", "extra", "overrides", "build_constraints")


def clip(text: str, limit: int) -> str:
    """The start and the end of a long text, saying how much was left out between them."""
    if len(text) <= limit:
        return text
    head = limit // 4
    return (
        f"{text[:head]}\n[... {len(text) - limit} characters left out ...]\n{text[head - limit :]}"
    )


def validate_recipe(recipe: dict) -> dict:
    """A recipe can choose versions and add packages. It cannot touch the repository.

    Raises ValueError on anything else: URLs, paths, environment markers and installer options
    would let a recipe substitute or drop the code being graded.
    """
    unknown = set(recipe) - {*RECIPE_LISTS, "python", "no_build_isolation"}
    if unknown:
        raise ValueError(f"unknown recipe fields: {sorted(unknown)}")
    python = recipe.get("python", "3.10")
    # A number would not reach the installer intact: 3.10 reads as 3.1.
    if not isinstance(python, str) or not PYTHON_VERSION.match(python):
        raise ValueError('python must be a string that looks like "3.10"')
    if not isinstance(recipe.get("no_build_isolation", False), bool):
        raise ValueError("no_build_isolation must be true or false")
    for field in RECIPE_LISTS:
        values = recipe.get(field, [])
        if not isinstance(values, list):
            raise ValueError(f"{field} must be a list of strings")
        pattern = APT_NAME if field == "apt" else REQUIREMENT
        for value in values:
            if not isinstance(value, str) or not pattern.fullmatch(value):
                raise ValueError(f"not allowed in {field}: {value!r}")
    return recipe


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def load_pyproject(repo: Path) -> dict:
    try:
        return tomllib.loads(read_text(repo / "pyproject.toml"))
    except tomllib.TOMLDecodeError:
        # Treat it as installable so that the installer reports the broken file.
        return {"project": {}}


def conda_pip_requirements(text: str) -> list[str]:
    """The entries of the "- pip:" section of a conda environment file."""
    requirements, indent = [], None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        depth = len(line) - len(line.lstrip())
        if indent is not None:
            if depth > indent and stripped.startswith("- "):
                requirements.append(stripped[2:].split(" #")[0].strip().strip("'\""))
                continue
            indent = None
        if re.match(r"-\s*pip\s*:\s*$", stripped):
            indent = depth
    return requirements


def requirements_files(repo: Path) -> list[str]:
    """requirements.txt if present, otherwise the variants that are not for development."""
    if (repo / "requirements.txt").is_file():
        return ["requirements.txt"]
    return sorted(
        path.name
        for path in repo.glob("requirements*.txt")
        if not re.search(r"dev|test|doc|lint", path.name)
    )


def detect(repo: Path) -> dict:
    """Which install files sit at the repository root, and what can be installed from them."""
    names = ["pyproject.toml", "setup.py", "environment.yml", "environment.yaml"]
    found = [name for name in names if (repo / name).is_file()]
    found += sorted(path.name for path in repo.glob("requirements*.txt"))
    pyproject = load_pyproject(repo)
    packaged = (repo / "setup.py").is_file() or bool(
        {"project", "build-system"} & set(pyproject) or pyproject.get("tool", {}).get("poetry")
    )
    conda = []
    for name in ("environment.yml", "environment.yaml"):
        conda = conda or conda_pip_requirements(read_text(repo / name))
    return {
        "files": found,
        "packaged": packaged,
        "requirements": requirements_files(repo),
        "conda_pip": conda,
    }


def requirement_names(repo: Path, filename: str, seen: set[str] | None = None) -> set[str]:
    """Package names a requirements file asks for on every platform, following -r includes."""
    seen = set() if seen is None else seen
    path = (repo / filename).resolve()
    if str(path) in seen:
        return set()
    seen.add(str(path))
    names = set()
    for line in read_text(path).splitlines():
        line = line.split(" #")[0].strip()
        include = re.match(r"(-r|--requirement)[\s=]+(\S+)", line)
        if include:
            names |= requirement_names(path.parent, include[2], seen)
        else:
            names |= names_in([line])
    return names


def names_in(requirements: list[str]) -> set[str]:
    """Names of plain requirements; options, paths, bare URLs and marked lines are skipped."""
    names = set()
    for line in requirements:
        match = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*($|[=<>!~@])", line)
        if match and ";" not in line:
            names.add(normalize_name(match[1]))
    return names


def declared_dependencies(repo: Path, plan: dict) -> set[str]:
    names = set()
    for filename in plan["requirements"]:
        names |= requirement_names(repo, filename)
    if plan["packaged"]:
        names |= names_in(load_pyproject(repo).get("project", {}).get("dependencies", []))
    if not plan["requirements"] and not plan["packaged"]:
        names |= names_in(plan["conda_pip"])
    return names


def exact_pins(repo: Path, plan: dict) -> dict[str, str]:
    """The exact versions asked for by the files that the check installs."""
    texts = [read_text(repo / name) for name in plan["requirements"]]
    if plan["packaged"]:
        texts += [read_text(repo / name) for name in ("setup.py", "pyproject.toml")]
    if not texts:
        texts = plan["conda_pip"]
    found = EXACT_PIN.findall("\n".join(texts))
    return {normalize_name(name): version for name, version in found}


def same_version(pinned: str, installed: str) -> bool:
    """Ignores local labels such as +cpu, post-release spelling and trailing zeros."""

    def normal(version: str) -> str:
        version = version.split("+")[0].replace("-", ".post")
        return re.sub(r"(\.0)+$", "", version)

    return normal(pinned) == normal(installed)


def release_numbers(version: str) -> tuple[int, ...]:
    """The leading dotted numbers, without trailing zeros."""
    match = re.match(r"\d+(\.\d+)*", version)
    numbers = [int(part) for part in match[0].split(".")] if match else [0]
    while numbers and not numbers[-1]:
        numbers.pop()
    return tuple(numbers)


def pypi_versions(name: str) -> list[str]:
    """Every version PyPI has released under a name; none if it has no such project."""
    request = urllib.request.Request(
        f"https://pypi.org/simple/{name}/",
        headers={"Accept": "application/vnd.pypi.simple.v1+json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)["versions"]
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return []
        raise


def wrong_packages(
    names: set[str], pins: dict[str, str], installed: dict[str, str], released=pypi_versions
) -> dict[str, str]:
    """Installed packages that only share the name of what was asked for, and why.

    Besides the known cases: a pin outside the whole range of versions PyPI ever released under
    that name was written for some other project, so replacing it installs a different one. A
    pin labelled +git names a build from a checkout, never a release, and says nothing.
    """
    wrong = {
        name: UNRELATED_PROJECTS[name] for name in names & set(installed) & set(UNRELATED_PROJECTS)
    }
    for (name, version), why in PLACEHOLDERS.items():
        if name in names and installed.get(name) == version:
            wrong[name] = why
    for name, pinned in pins.items():
        if name not in installed or "+git" in pinned or same_version(pinned, installed[name]):
            continue
        versions = [release_numbers(version) for version in released(name)]
        if versions and not min(versions) <= release_numbers(pinned) <= max(versions):
            wrong.setdefault(name, f"PyPI never had a release near the pinned {pinned}")
    return wrong


def importable(name: str) -> bool:
    return name.isidentifier() and not name.startswith("_") and name not in NOT_PACKAGES


def source_packages(repo: Path) -> list[str]:
    return sorted(
        {
            path.parent.name
            for pattern in ("*/__init__.py", "src/*/__init__.py")
            for path in repo.glob(pattern)
            if importable(path.parent.name)
        }
    )


def import_targets(repo: Path, top_level: list[str], project: str) -> list[str]:
    """The modules the repository's own package should provide.

    Build backends other than setuptools do not record them, so they are then read from the source
    tree: everything under src/, else the package named like the project, else every package.
    """
    declared = sorted({name for name in top_level if importable(name)})
    if declared:
        return declared
    packages = source_packages(repo)
    in_src = [name for name in packages if (repo / "src" / name).is_dir()]
    named = [name for name in packages if name.lower() == normalize_name(project).replace("-", "_")]
    return in_src or named or packages


def classify_failure(log: str) -> str:
    for reason, pattern in FAILURE_REASONS:
        if re.search(pattern, log):
            return reason
    return "other"


def run(command: list[str], timeout: int, cwd: Path, env: dict | None = None):
    """Return (exit code, combined output). The exit code is None on timeout."""
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        start_new_session=True,
    )
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, 9)
        output, _ = process.communicate()
        return None, output
    return process.returncode, output


def clone(spec: dict, repo: Path) -> tuple[str | None, str]:
    """Return (commit, log). The commit is None if the clone failed."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"}
    commands = [["git", "clone", "--quiet", "--depth", "1", spec["repo_url"], str(repo)]]
    if spec.get("commit"):
        commands += [
            ["git", "-C", str(repo), "fetch", "--quiet", "--depth", "1", "origin", spec["commit"]],
            ["git", "-C", str(repo), "checkout", "--quiet", spec["commit"]],
        ]
    for command in commands:
        code, output = run(command, CLONE_TIMEOUT, repo.parent, env)
        if code != 0:
            return None, output or "clone timed out"
    # As "git clone --recursive" would. A submodule that cannot be fetched is left empty.
    submodules = ["submodule", "update", "--quiet", "--init", "--recursive", "--depth", "1"]
    run(["git", "-C", str(repo), *submodules], CLONE_TIMEOUT, repo, env)
    return run(["git", "-C", str(repo), "rev-parse", "HEAD"], 60, repo)[1].strip(), ""


def allows(specifier: str, version: str) -> bool:
    """Whether a requires-python specifier admits some patch release of a "3.x" version."""
    minor = tuple(map(int, version.split(".")))
    for clause in specifier.split(","):
        match = re.match(r"\s*(>=|<=|==|!=|~=|>|<)\s*(\d+(\.\d+)*)(\.\*)?", clause)
        if not match:
            continue
        operator, parts = match[1], tuple(map(int, match[2].split(".")))
        bound = (*parts, 0)[:2]
        patch_given = len(parts) > 2
        if operator == ">=" and minor < bound:
            return False
        if operator == ">" and (minor < bound or (minor == bound and not patch_given)):
            return False
        if operator == "<=" and minor > bound:
            return False
        if operator == "<" and (minor > bound or (minor == bound and not any(parts[2:]))):
            return False
        if operator == "==" and minor != bound:
            return False
        if operator == "!=" and minor == bound and not patch_given:
            return False
        if operator == "~=" and (minor[0] != bound[0] or (not patch_given and minor < bound)):
            return False
        if operator == "~=" and patch_given and minor != bound:
            return False
    return True


def available(version: str) -> str:
    return max(version, OLDEST_PYTHON, key=lambda v: tuple(map(int, v.split("."))))


def python_request(repo: Path, plan: dict, recipe: dict) -> str:
    """The recipe's Python, else one the repository pins, else the default."""
    if "python" in recipe:
        return recipe["python"]
    for name in ("environment.yml", "environment.yaml"):
        pin = re.search(r"^\s*-\s*python\s*=+\s*(3\.\d+)", read_text(repo / name), re.MULTILINE)
        if pin:
            return available(pin[1])
    pin = re.match(r"\s*(3\.\d+)", read_text(repo / ".python-version"))
    if pin:
        return available(pin[1])
    if plan["packaged"]:
        requires = load_pyproject(repo).get("project", {}).get("requires-python")
        if requires:
            return next((v for v in PYTHON_PREFERENCE if allows(requires, v)), requires)
    return PYTHON_PREFERENCE[0]


def uv_readable(repo: Path, filename: str) -> str:
    """pip installs "-e git+..." lines and uv refuses them, so they are made non-editable."""
    text = read_text(repo / filename)
    readable = re.sub(r"^(-e|--editable)[ =]+(?=git\+)", "", text, flags=re.MULTILINE)
    if readable == text:
        return filename
    (repo / f".repairgym-{filename}").write_text(readable)
    return f".repairgym-{filename}"


def install(
    repo: Path, venv: Path, plan: dict, recipe: dict, exclude_newer: str | None = None
) -> tuple[int | None, str]:
    log = ""

    def step(command: list[str], env: dict | None = None):
        nonlocal log
        code, output = run(command, INSTALL_TIMEOUT, repo, env)
        log += f"$ {' '.join(command)}\n{output}\n"
        return code

    if recipe.get("apt"):
        for command in (["update"], ["install", "-y", "--no-install-recommends", *recipe["apt"]]):
            code = step(["sudo", "apt-get", *command])
            if code != 0:
                return code, log
    # A repository's uv settings can demand another uv version, which pip users never notice.
    code = step(
        ["uv", "venv", "--no-config", "--python", python_request(repo, plan, recipe), str(venv)]
    )
    if code != 0:
        return code, log

    # Like pip, and unlike uv by default, consider every configured index for every package.
    env = {
        **os.environ,
        "VIRTUAL_ENV": str(venv),
        "UV_TORCH_BACKEND": "cpu",
        "UV_INDEX_STRATEGY": "unsafe-best-match",
    }
    if exclude_newer:
        env["UV_EXCLUDE_NEWER"] = exclude_newer
        if exclude_newer < PYTORCH_INDEX_DATED_FROM:
            del env["UV_TORCH_BACKEND"]
    pip = ["uv", "pip", "install", "--python", str(venv / "bin" / "python")]
    options = []
    for field, flag in (("overrides", "--override"), ("build_constraints", "--build-constraint")):
        if recipe.get(field):
            path = venv / f"{field}.txt"
            path.write_text("\n".join(recipe[field]) + "\n")
            options += [flag, str(path)]
    if recipe.get("pre_install"):
        code = step([*pip, *options, *recipe["pre_install"]], env)
        if code != 0:
            return code, log
    if recipe.get("no_build_isolation"):
        options.append("--no-build-isolation")

    targets = [arg for name in plan["requirements"] for arg in ("-r", uv_readable(repo, name))]
    if plan["packaged"]:
        targets += ["-e", "."]
    if not targets:
        targets = plan["conda_pip"]
    command = [*pip, *options, *targets, *recipe.get("extra", [])]
    before = len(log)
    code = step(command, env)
    output = log[before:]
    flags = [flag for marker, flag in UV_ONLY_FAILURES if marker in output]
    cpu_backend = CPU_BACKEND_FAILURE.search(output)
    if code not in (0, None) and (flags or cpu_backend):
        if cpu_backend:
            env.pop("UV_TORCH_BACKEND", None)
        code = step([*command, *flags], env)
    return code, log


# Runs in the target environment to find what was installed.
INSPECT = """
import importlib.metadata as metadata, json, sys
repo_uri, installed, from_url, top_level, project = sys.argv[1], {}, [], [], None
for dist in metadata.distributions():
    installed[dist.metadata["Name"]] = dist.version
    url = json.loads(dist.read_text("direct_url.json") or "{}").get("url", "")
    if url:
        from_url.append(dist.metadata["Name"])
    if url.rstrip("/") == repo_uri:
        project = dist.metadata["Name"]
        top_level += (dist.read_text("top_level.txt") or "").split()
found = {"installed": installed, "from_url": from_url, "top_level": top_level, "project": project}
print(json.dumps(found))
"""

IMPORT = """
import importlib, json, sys
module = importlib.import_module(sys.argv[1])
paths = [getattr(module, "__file__", None), *getattr(module, "__path__", [])]
print("\\nIMPORTED " + json.dumps([p for p in paths if p]))
"""


def import_from_repo(python: Path, module: str, repo: Path, cwd: Path) -> str | None:
    """Return None if the module imports from the repository, otherwise what went wrong."""
    code, output = run([str(python), "-I", "-c", IMPORT, module], IMPORT_TIMEOUT, cwd)
    lines = [line for line in output.splitlines() if line.startswith("IMPORTED ")]
    if code != 0 or not lines:
        return output[-1000:] or f"import exited with {code}"
    paths = json.loads(lines[-1].removeprefix("IMPORTED "))
    if not from_checkout(paths, repo):
        return f"{module} resolved outside the repository: {paths}"
    return None


def from_checkout(paths: list[str], repo: Path) -> bool:
    """Whether an imported module, given its file and search paths, is the repository's.

    A namespace package under a setuptools editable install can list only the finder's placeholder.
    """
    real = [Path(path) for path in paths if Path(path).is_absolute()]
    if not real:
        return any(path.startswith("__editable__") for path in paths)
    return any(path.resolve().is_relative_to(repo.resolve()) for path in real)


def check(spec: dict) -> dict:
    """Clone, install and import. "outcome" is the furthest point reached.

    clone_failed, no_install_file, conda_only, install_failed, import_failed,
    deps_installed (nothing of the repository's own to import) or imports.
    """
    recipe = validate_recipe(spec.get("recipe") or {})
    workdir = Path(spec.get("workdir", "/tmp/repairgym"))
    shutil.rmtree(workdir, ignore_errors=True)
    workdir.mkdir(parents=True)
    repo, venv, empty = workdir / "repo", workdir / "venv", workdir / "empty"
    empty.mkdir()
    result = {
        "commit": None,
        "reason": None,
        "files": [],
        "modules": [],
        "log": "",
        "versions": {},
        "installed": {},
        "pins": {},
    }

    def done(outcome: str, reason: str | None = None, log: str = "") -> dict:
        return {**result, "outcome": outcome, "reason": reason, "log": clip(log, LOG_CHARS)}

    result["commit"], log = clone(spec, repo)
    if not result["commit"]:
        return done("clone_failed", log=log)
    plan = detect(repo)
    result["files"] = plan["files"]
    if not (plan["packaged"] or plan["requirements"] or plan["conda_pip"]):
        conda = any(name.startswith("environment.") for name in plan["files"])
        return done("conda_only" if conda else "no_install_file")
    declared = declared_dependencies(repo, plan)
    result["pins"] = exact_pins(repo, plan)

    code, log = install(repo, venv, plan, recipe, spec.get("exclude_newer"))
    if code != 0:
        return done("install_failed", "timeout" if code is None else classify_failure(log), log)

    python = venv / "bin" / "python"
    code, output = run([str(python), "-I", "-c", INSPECT, repo.resolve().as_uri()], 120, empty)
    if code != 0:
        return done("install_failed", "broken_environment", log + output)
    environment = json.loads(output.splitlines()[-1])
    installed = {normalize_name(name): v for name, v in environment["installed"].items()}
    # What was installed for each declared dependency, so a passing recipe can be inspected.
    result["versions"] = {name: installed[name] for name in sorted(declared & set(installed))}
    # The whole environment, for grading that asks more than this check does.
    result["installed"] = dict(sorted(installed.items()))
    requested = {
        normalize_name(re.match(r"[A-Za-z0-9._-]+", requirement)[0])
        for field in ("pre_install", "extra", "overrides")
        for requirement in recipe.get(field, [])
    }
    # Only packages taken from an index: a repository may name the right one by its URL.
    from_url = {normalize_name(name) for name in environment["from_url"]}
    indexed = {name: version for name, version in installed.items() if name not in from_url}
    wrong = wrong_packages(declared | requested, result["pins"], indexed)
    if wrong:
        return done("install_failed", "wrong_package", f"{log}\nwrong packages: {wrong}")
    missing = declared - set(installed)
    if missing:
        return done("install_failed", "declared_dependency_missing", f"{log}\nmissing: {missing}")
    if not plan["packaged"]:
        return done("deps_installed", log=log)
    if not environment["project"]:
        return done("install_failed", "repository_package_missing", log)

    modules = import_targets(repo, environment["top_level"], environment["project"])
    result["modules"] = modules
    if not modules:
        return done("deps_installed", log=log)
    errors = {name: import_from_repo(python, name, repo, empty) for name in modules}
    errors = {name: error for name, error in errors.items() if error}
    if errors:
        text = "\n".join(f"import {name}:\n{error}" for name, error in errors.items())
        return done("import_failed", classify_failure(text), text)
    return done("imports", log=log)


def main() -> None:
    spec = json.loads(Path(sys.argv[1]).read_text())
    print("\n" + RESULT_MARKER + json.dumps(check(spec)))


if __name__ == "__main__":
    main()
