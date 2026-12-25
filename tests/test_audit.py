import pytest
from conftest import Sandboxes

from repairgym import audit, cli, records, report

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


def test_search_arms_are_compared_on_shared_tasks():
    def episode(repo, search, reward):
        return {"repo_url": repo, "model": "m", "search": search, "reward": reward, "error": None}

    text = report.repair_report(
        [episode("a", True, 1), episode("a", False, 0), episode("b", True, 0)]
    )
    assert "Paired tasks: 1. Repaired only with search: 1; only without: 0." in text
    assert "| with search | 1/2 = 50%" in text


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
