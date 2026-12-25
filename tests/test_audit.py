from xml.etree import ElementTree

import pytest
from conftest import Sandboxes

from repairgym import audit, charts, check, cli, records, report, tasks

REPOS = [
    {"arxiv_id": "1", "repo_url": "https://github.com/a/one"},
    {"arxiv_id": "2", "repo_url": "https://github.com/A/One"},
    {"arxiv_id": "3", "repo_url": None},
]
RESULT = {"outcome": "imports", "reason": None, "commit": "c", "log": ""}


def test_finished_repositories_are_skipped_and_sandboxes_killed(tmp_path):
    path, factory = tmp_path / "audit.jsonl", Sandboxes(RESULT)
    audit.run_audit(REPOS, path, factory, log=lambda line: None)
    audit.run_audit(REPOS, path, factory, log=lambda line: None)
    assert len(factory.created) == 1 and factory.created[0].killed
    assert [r["outcome"] for r in records.read(path)] == ["imports"]


def test_infrastructure_errors_are_retried_and_not_counted(tmp_path):
    path, broken = tmp_path / "audit.jsonl", Sandboxes(None)
    audit.run_audit(REPOS, path, broken, log=lambda line: None)
    assert records.read(path)[0]["outcome"] == "infra_error" and broken.created[0].killed
    assert report.latest(records.read(path)) == []
    audit.run_audit(REPOS, path, Sandboxes(RESULT), log=lambda line: None)
    assert [r["outcome"] for r in report.latest(records.read(path))] == ["imports"]


def test_wilson_interval():
    assert report.wilson(8, 10) == pytest.approx((0.4902, 0.9433), abs=1e-4)
    assert report.wilson(0, 10)[0] == 0


def test_report_separates_installed_from_importable(tmp_path):
    for arxiv_id, outcome in enumerate(["imports", "deps_installed", "import_failed"]):
        url = f"https://github.com/a/{arxiv_id}"
        records.append(tmp_path / "repos.jsonl", {"repo_url": url, "source": "search"})
        records.append(
            tmp_path / "audit.jsonl",
            {"repo_url": url, "outcome": outcome, "reason": None, "seconds": 10},
        )
    cli.main(["report", "--dir", str(tmp_path)])
    text = (tmp_path / "report.md").read_text()
    assert "Dependencies installed: 3/3 = 100%" in text
    assert "with a package to import: 1/2 = 50%" in text


def test_search_arms_are_compared_on_tasks_every_arm_finished():
    def episode(repo, search, reward):
        grade = {"outcome": "imports", "versions": {"torch": "2.0.1"}, "pins": {"torch": "1.0"}}
        return {
            "repo_url": repo,
            "model": "m",
            "search": search,
            "reward": reward,
            "error": None,
            "grade": grade,
            "usage": {"usd_model": 0.5, "searches": 1},
            "seconds": 1,
        }

    tasks = [{"repo_url": "a"}, {"repo_url": "b"}]
    reversed_pass = episode("a", False, 0) | {"regraded": True}
    episodes = [episode("a", True, 1), reversed_pass, episode("b", True, 1)]
    text = report.repair_report(tasks, episodes)
    assert "which the table uses: 1." in text
    assert "| m | yes | 1 | 1 | 1/1 = 100% (95% CI 21% to 100%) | 1 | 0 |" in text
    assert "repaired only with search 1, only without 0" in text
    assert "graded again after the check was changed: 1, of which 1 no longer pass" in text


def test_pins_are_read_from_installed_files_and_compared_loosely(tmp_path):
    (tmp_path / "requirements.txt").write_text(
        "torch==2.0.1+cu118  # gpu\nTiny_Net[x] == 1.0\nnumpy>=1\n# old==0.1\n"
    )
    pins = check.exact_pins(tmp_path, check.detect(tmp_path))
    assert pins == {"torch": "2.0.1+cu118", "tiny-net": "1.0"}
    grade = {"pins": pins, "versions": {"torch": "2.0.1+cpu", "tiny-net": "1.0.0"}}
    assert report.changed_pins(grade) == []
    assert report.changed_pins(grade | {"versions": {"torch": "2.1.0"}}) == ["torch"]


def test_a_project_that_only_shares_a_name_is_recognized():
    releases = {"lib": ["0.1.0", "0.2.0"], "gone": [], "real": ["1.14.0", "1.15.1"]}
    installed = {"lib": "0.2.0", "gone": "1", "real": "1.14.1", "clip": "0.2.0"}
    pins = {"lib": "1.0", "gone": "2", "real": "1.14.2"}

    wrong = check.wrong_packages({"clip", "real"}, pins, installed, releases.__getitem__)

    assert sorted(wrong) == ["clip", "lib"]


def test_a_known_unrelated_project_is_ignored_unless_asked_for():
    assert check.wrong_packages({"torch"}, {}, {"utils": "1.0", "torch": "2"}) == {}


def test_tasks_leave_out_what_a_recipe_cannot_fix():
    def failure(name, reason="build_failure", log="", outcome="install_failed", modules=()):
        record = {"repo_url": name, "reason": reason, "log": log, "outcome": outcome}
        return record | {"modules": list(modules)}

    results = [
        failure("fixable"),
        failure("gpu", "needs_gpu"),
        failure("files", log="does not appear to be a Python project"),
        failure("own", "missing_module", "No module named 'pkg.x'", "import_failed", ["pkg"]),
        failure("fine", "missing_module", "No module named 'torch'", "import_failed", ["pkg"]),
        failure("passes", outcome="imports"),
    ]
    kept, excluded = tasks.eligible(results)
    assert [r["repo_url"] for r in kept] == ["fine", "fixable"]
    assert sum(excluded.values()) == 3


def test_cohorts_are_shown_apart_and_only_clear_differences_are_listed():
    def cohort(name, successes):
        results = [
            {"repo_url": f"{name}{n}", "outcome": "imports" if n < successes else "install_failed"}
            for n in range(40)
        ]
        repos = [{"repo_url": r["repo_url"], "source": "search"} for r in results]
        return name, "rule", repos, results

    text = report.cohort_report([cohort("a", 38), cohort("b", 10), cohort("c", 35)])
    assert "- Dependencies installed: a and b" in text
    assert "- Dependencies installed: b and c" in text
    assert "- Dependencies installed: a and c" not in text


def test_charts_are_drawn_from_counts():
    svg = charts.bar_chart("A & B", "note", [("group", [(1, 4), (3, 4)])], ["one", "two"])
    ElementTree.fromstring(svg)
    assert "1/4" in svg and "3/4" in svg and 'width="117.5"' in svg
