import json
from pathlib import Path

from repairgym import baselines, grading, repeats, site

RUN = Path(__file__).parents[1] / "results" / "repair"


def episode(versions: dict, outcome: str = "imports", recipe: dict | None = None) -> dict:
    return {
        "repo_url": "r",
        "model": "m",
        "search": False,
        "recipe": recipe or {},
        "grade": {"outcome": outcome, "versions": versions, "log": ""},
    }


def evidence(constraints: dict, unreleased: tuple = (), reviewed: tuple = ("torch", "numpy")):
    return {
        "constraints": {"r": constraints},
        "unreleased": list(unreleased),
        "packages": {name: {"verdict": "intended"} for name in reviewed},
    }


def level(versions: dict, limits: dict, **kwargs) -> str:
    outcome = kwargs.pop("outcome", "imports")
    return grading.assess(episode(versions, outcome), evidence(limits, **kwargs))["level"]


def test_a_name_that_was_not_reviewed_only_passes_the_check():
    assert level({"clip": "1.0"}, {}) == "check"
    result = grading.assess(episode({}, recipe={"extra": ["mystery>=1"]}), evidence({}))
    assert result["level"] == "check" and "mystery" in result["why"]


def test_moved_pins_and_broken_ranges_stop_at_identity():
    assert level({"torch": "2.0.0"}, {"torch": ["==1.13.1"]}) == "identity"
    assert level({"numpy": "2.1.0"}, {"numpy": ["<2"]}) == "identity"


def test_cpu_builds_and_local_labels_do_not_count_as_moved():
    assert level({"torch": "2.7.1+cpu"}, {"torch": ["==2.7.1+cu128"]}) == "imports"


def test_a_pin_that_never_existed_may_move_within_its_minor_version():
    limits = {"torch": ["==2.1.9"]}
    gone = ("torch==2.1.9",)
    assert level({"torch": "2.1.2"}, limits, unreleased=gone) == "imports"
    assert level({"torch": "2.2.0"}, limits, unreleased=gone) == "identity"
    assert level({"torch": "2.1.2"}, limits) == "identity"


def test_installing_without_an_import_stops_before_the_last_level():
    assert level({}, {}, outcome="deps_installed") == "constraints"


def test_constraints_are_read_without_running_setup_py(tmp_path):
    (tmp_path / "setup.py").write_text(
        "raise SystemExit\nsetup(install_requires=['numpy<2', 'einops'])\n"
    )
    (tmp_path / "requirements.txt").write_text("torch==2.1.0\npywin32==1 ; os_name == 'nt'\n")
    assert grading.constraints(tmp_path) == {"einops": [], "numpy": ["<2"], "torch": ["==2.1.0"]}


def test_committed_grades_and_site_match_the_result_files(tmp_path):
    """The published numbers can be rebuilt offline from what is committed."""
    for name in ("tasks.jsonl", "evidence.json"):
        (tmp_path / name).write_text((RUN / name).read_text())
    again = RUN.parent / "repeats"
    repeated = tmp_path / "repeats"
    repeated.mkdir()
    for name in ("episodes.jsonl", "errors.jsonl", "evidence.json", "unscored.jsonl"):
        if (again / name).exists():
            (repeated / name).write_text((again / name).read_text())
    script_runs = RUN.parent / "baselines"
    scripts = tmp_path / "baselines"
    scripts.mkdir()
    for name in ("episodes.jsonl", "errors.jsonl", "evidence.json"):
        (scripts / name).write_text((script_runs / name).read_text())
    baselines.write_report(tmp_path, scripts)
    for name in ("strict.jsonl", "report.md"):
        assert (scripts / name).read_text() == (script_runs / name).read_text(), name
    repeats.write_report(tmp_path, repeated)
    for name in ("strict.jsonl", "report.md"):
        assert (repeated / name).read_text() == (again / name).read_text()
    site.build(tmp_path, tmp_path / "site", repeated)
    docs = RUN.parents[1] / "docs"
    for name in ("data.js", "index.html"):
        assert (tmp_path / "site" / name).read_text() == (docs / name).read_text()
    data = json.loads((docs / "data.js").read_text().removeprefix("window.REPAIRGYM = ")[:-2])
    assert len(data["tasks"]) == 50


def test_a_limit_with_a_marker_holds_where_the_marker_applies(tmp_path):
    (tmp_path / "requirements.txt").write_text(
        'a~=0.6.0; platform_system == "Linux"\nb<1; python_version < "3.7"\n'
    )
    declared = grading.constraints(tmp_path)
    grade = {"installed": {"a": "0.4.1", "b": "2.0"}, "versions": {}}
    broken, checked, _ = grading.violations(grade, declared, set())
    assert (len(broken), checked) == (1, 1) and broken[0].startswith("a~=0.6.0")
