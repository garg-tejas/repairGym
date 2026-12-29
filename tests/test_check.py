import json
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import make_repo

from repairgym import check

ENVIRONMENT_YML = """\
name: x
dependencies:
  - python=3.9
  - numpy
  - pip:
    - einops==0.8.0  # pinned
    - "timm"
  - scipy
"""


def test_detect_reads_the_install_files(tmp_path):
    make_repo(
        tmp_path,
        {
            "pyproject.toml": "[tool.ruff]\nline-length = 90\n",
            "requirements.txt": "numpy\n",
            "requirements-dev.txt": "pytest\n",
            "environment.yml": ENVIRONMENT_YML,
        },
    )
    plan = check.detect(tmp_path)
    assert plan["packaged"] is False, "a pyproject with only tool settings cannot be installed"
    assert plan["requirements"] == ["requirements.txt"]
    assert plan["conda_pip"] == ["einops==0.8.0", "timm"]


def test_declared_dependencies_follow_includes_and_skip_marked_lines(tmp_path):
    (tmp_path / "requirements.txt").write_text(
        "-r extra/base.txt\nTorch>=2.0\npywin32 ; sys_platform == 'win32'\n--pre\n"
        "git+https://github.com/a/b\nflash_attn @ https://example.com/f.whl\n"
    )
    (tmp_path / "extra").mkdir()
    (tmp_path / "extra" / "base.txt").write_text("scikit_learn==1.0  # pinned\n")
    plan = check.detect(tmp_path)
    assert check.declared_dependencies(tmp_path, plan) == {"torch", "scikit-learn", "flash-attn"}


@pytest.mark.parametrize(
    "recipe",
    [
        {"extra": ["git+https://github.com/a/stub"]},
        {"extra": ["stub @ file:///tmp/stub"]},
        {"extra": ["./stub"]},
        {"extra": ["--index-url=https://evil.example"]},
        {"overrides": ["numpy ; sys_platform == 'never'"]},
        {"apt": ["gcc-"]},
        {"apt": ["-o=APT::x"]},
        {"python": "/usr/bin/python"},
        {"run": "rm -rf tests"},
        {"extra": "numpy"},
        {"no_build_isolation": "yes"},
        {"python": 3.1},
    ],
)
def test_recipes_cannot_bring_code_paths_or_removals(recipe):
    with pytest.raises(ValueError):
        check.validate_recipe(recipe)


def test_recipes_may_choose_versions_and_packages():
    recipe = {
        "python": "3.9",
        "apt": ["g++", "libssl-dev"],
        "extra": ["uvicorn[standard]>=0.20,<1"],
        "overrides": ["numpy<2"],
        "no_build_isolation": True,
    }
    assert check.validate_recipe(recipe) == recipe


@pytest.mark.parametrize(
    "requires, version",
    [
        (">=3.8", "3.11"),
        (">=3.12", "3.12"),
        (">=3.8,<3.11", "3.10"),
        ("==3.9.*", "3.9"),
        ("~=3.12", "3.12"),
        ("<=3.9", "3.9"),
        (">3.11", "3.12"),
    ],
)
def test_python_choice_respects_requires_python(tmp_path, requires, version):
    (tmp_path / "pyproject.toml").write_text(f'[project]\nrequires-python = "{requires}"\n')
    assert check.python_request(tmp_path, {"packaged": True}, {}) == version


@pytest.mark.parametrize(
    "log, reason",
    [
        ("error: No solution found when resolving dependencies", "resolution_conflict"),
        ("error: Failed to download and build `x`\n cause: Failed to parse: y", "build_failure"),
        ("error: Unexpected '_', expected '-c', '-e'", "invalid_metadata"),
        ("Failed to build `x`\nfatal error: Python.h: No such file", "system_library"),
        ("Failed to build `x`\nModuleNotFoundError: No module named 'torch'", "missing_module"),
        ("OSError: CUDA_HOME environment variable is not set", "needs_gpu"),
        ("error: can't find Rust compiler", "system_library"),
        ("something new", "other"),
    ],
)
def test_failure_reasons(log, reason):
    assert check.classify_failure(log) == reason


def test_import_targets_prefer_what_the_package_declares(tmp_path):
    for package in ("src/method", "showcase", "tests"):
        (tmp_path / package).mkdir(parents=True)
        (tmp_path / package / "__init__.py").touch()
    assert check.import_targets(tmp_path, ["declared", "tests"], "x") == ["declared"]
    assert check.import_targets(tmp_path, [], "x") == ["method"]
    (tmp_path / "src" / "method" / "__init__.py").unlink()
    assert check.import_targets(tmp_path, [], "Showcase") == ["showcase"]


def test_import_must_resolve_inside_the_repository(tmp_path):
    python = Path(sys.executable)
    assert "outside the repository" in check.import_from_repo(python, "json", tmp_path, tmp_path)
    assert "No module named" in check.import_from_repo(python, "absent_xyz", tmp_path, tmp_path)


def run_check(tmp_path, files, **spec):
    source = make_repo(tmp_path / "source", files)
    return check.check({"repo_url": str(source), "workdir": str(tmp_path / "work"), **spec})


@pytest.mark.parametrize(
    "files, outcome",
    [
        ({"README.md": "hi"}, "no_install_file"),
        ({"environment.yml": "dependencies:\n  - numpy\n"}, "conda_only"),
        ({"requirements.txt": "# nothing to download\n"}, "deps_installed"),
    ],
)
def test_outcomes_without_downloads(tmp_path, files, outcome):
    assert run_check(tmp_path, files)["outcome"] == outcome


def test_a_missing_repository_is_a_clone_failure(tmp_path):
    spec = {"repo_url": str(tmp_path / "nowhere"), "workdir": str(tmp_path / "work")}
    assert check.check(spec)["outcome"] == "clone_failed"


def test_the_script_prints_its_result_for_the_host(tmp_path):
    source = make_repo(tmp_path / "source", {"README.md": "hi"})
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"repo_url": str(source), "workdir": str(tmp_path / "work")}))
    output = subprocess.run(
        [sys.executable, check.__file__, str(spec)], capture_output=True, text=True, check=True
    ).stdout
    result = json.loads(output.splitlines()[-1].removeprefix(check.RESULT_MARKER))
    assert result["outcome"] == "no_install_file" and len(result["commit"]) == 40


@pytest.fixture
def installed(monkeypatch):
    """Stand in for the installer: a real venv holding hand-written package metadata."""

    def configure(dependencies=(), from_repo=True, path="src"):
        def install(repo, venv, plan, recipe, exclude_newer=None):
            subprocess.run([sys.executable, "-m", "venv", "--without-pip", venv], check=True)
            site = next((venv / "lib").glob("python*")) / "site-packages"
            (site / "method.pth").write_text(f"{repo / path}\n")
            for name in ("method", *dependencies):
                info = site / f"{name}-1.0.dist-info"
                info.mkdir()
                (info / "METADATA").write_text(f"Name: {name}\nVersion: 1.0\n")
            if from_repo:
                url = json.dumps({"url": repo.resolve().as_uri()})
                (site / "method-1.0.dist-info" / "direct_url.json").write_text(url)
            (site / "stub").mkdir()
            (site / "stub" / "__init__.py").touch()
            return 0, "installed"

        monkeypatch.setattr(check, "install", install)

    return configure


PACKAGE = {
    "pyproject.toml": '[project]\nname = "method"\ndependencies = ["numpy>=1"]\n',
    "src/method/__init__.py": "",
}


def test_a_package_that_imports_from_the_repository_passes(tmp_path, installed):
    installed(dependencies=["numpy"])
    result = run_check(tmp_path, PACKAGE)
    assert (result["outcome"], result["modules"]) == ("imports", ["method"])


@pytest.mark.parametrize(
    "setup, outcome, reason",
    [
        ({}, "install_failed", "declared_dependency_missing"),
        (
            {"dependencies": ["numpy"], "from_repo": False},
            "install_failed",
            "repository_package_missing",
        ),
        ({"dependencies": ["numpy"], "path": "elsewhere"}, "import_failed", "missing_module"),
    ],
)
def test_the_grade_cannot_be_reached_by_leaving_things_out(
    tmp_path, installed, setup, outcome, reason
):
    installed(**setup)
    result = run_check(tmp_path, PACKAGE)
    assert (result["outcome"], result["reason"]) == (outcome, reason)


def test_a_stand_in_package_outside_the_repository_fails(tmp_path, installed):
    installed(path="src")
    files = {"setup.py": "", "stub/__init__.py": "raise ImportError"}
    result = run_check(tmp_path, files)
    assert result["outcome"] == "import_failed"
    assert "outside the repository" in result["log"]


def test_editable_git_requirements_are_made_readable_by_uv(tmp_path):
    (tmp_path / "requirements.txt").write_text("-e git+https://github.com/a/b#egg=b\n-e .\n")
    name = check.uv_readable(tmp_path, "requirements.txt")
    assert (tmp_path / name).read_text() == "git+https://github.com/a/b#egg=b\n-e .\n"


def test_a_python_too_old_to_obtain_is_replaced_by_the_oldest_available(tmp_path):
    (tmp_path / ".python-version").write_text("3.7\n")
    assert check.python_request(tmp_path, {"packaged": False}, {}) == check.OLDEST_PYTHON


@pytest.mark.parametrize(
    "error, retried",
    [("Failed to fetch: https://download.pytorch.org/whl/xformers-1.whl", True), ("boom", False)],
)
def test_cpu_backend_failures_are_retried_without_it(tmp_path, monkeypatch, error, retried):
    backends = []

    def run(command, timeout, cwd, env=None):
        if command[1] == "venv":
            return 0, ""
        backends.append(env.get("UV_TORCH_BACKEND"))
        return (1, error) if env.get("UV_TORCH_BACKEND") else (0, "")

    monkeypatch.setattr(check, "run", run)
    plan = {"requirements": ["requirements.txt"], "packaged": False, "conda_pip": []}
    code, _ = check.install(tmp_path, tmp_path / "venv", plan, {})
    assert (code, backends) == ((0, ["cpu", None]) if retried else (1, ["cpu"]))


def test_a_project_that_demands_another_uv_is_installed_without_its_uv_settings(
    tmp_path, monkeypatch
):
    commands = []

    def run(command, timeout, cwd, env=None):
        commands.append(command)
        if command[1] == "pip" and "--no-config" not in command:
            return 2, "error: Required uv version `==0.9.8` does not match"
        return 0, ""

    monkeypatch.setattr(check, "run", run)
    plan = {"requirements": [], "packaged": True, "conda_pip": []}
    assert check.install(tmp_path, tmp_path / "venv", plan, {})[0] == 0
    assert commands[-1][-1] == "--no-config"


def test_only_modules_from_the_checkout_count(tmp_path):
    placeholder = "__editable__.method-0.1.finder.__path_hook__"
    assert check.from_checkout([str(tmp_path / "method" / "__init__.py")], tmp_path)
    assert check.from_checkout([placeholder], tmp_path)
    assert not check.from_checkout(["/site-packages/method", placeholder], tmp_path)
    assert not check.from_checkout([], tmp_path)


def test_placeholders_fail_and_a_git_built_pin_says_nothing():
    wrong = check.wrong_packages(
        {"cuml-cu11"},
        {"quippy-ase": "0.9+gitnone"},
        {"cuml-cu11": "0.0.1", "quippy-ase": "0.10.3"},
        released=lambda name: ["0.9.4", "0.10.3"],
    )
    assert list(wrong) == ["cuml-cu11"]
