from datetime import date

from conftest import make_repo

from repairgym import baselines, check

REQUIREMENTS = """\
numpy==1.21.0
torch>=1.8,<2
transformers[torch]==4.20.0
timm
scipy==1.*
"""


def test_scripts_lift_only_the_limits_they_name(tmp_path):
    make_repo(tmp_path, {"requirements.txt": REQUIREMENTS})

    assert baselines.unpinned(tmp_path, keep_ranges=True) == ["numpy", "transformers[torch]"]
    assert baselines.unpinned(tmp_path, keep_ranges=False) == [
        "numpy",
        "scipy",
        "torch",
        "transformers[torch]",
    ]
    check.validate_recipe({"overrides": baselines.unpinned(tmp_path, keep_ranges=False)})


def test_the_dated_python_was_a_year_old_and_the_project_allows_it(tmp_path):
    make_repo(tmp_path, {"requirements.txt": "numpy\n"})
    assert baselines.dated_python(tmp_path, date(2023, 3, 1)) == "3.10"
    assert baselines.dated_python(tmp_path, date(2023, 11, 1)) == "3.11"

    make_repo(
        tmp_path,
        {"pyproject.toml": '[project]\nname = "x"\nversion = "1"\nrequires-python = "<3.10"\n'},
    )
    assert baselines.dated_python(tmp_path, date(2023, 3, 1)) == "3.9"

    make_repo(tmp_path, {".python-version": "3.9\n"})
    assert baselines.dated_python(tmp_path, date(2023, 3, 1)) is None


def test_an_old_date_takes_pytorch_from_pypi(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(
        check, "run", lambda command, timeout, cwd, env=None: seen.append(env) or (0, "")
    )
    plan = {"requirements": [], "packaged": False, "conda_pip": [], "python": None}

    for until in (None, "2023-03-01T00:00:00Z", "2024-06-01T00:00:00Z"):
        check.install(tmp_path, tmp_path / "venv", plan, {}, until)
    environments = [env for env in seen if env]

    assert "UV_EXCLUDE_NEWER" not in environments[0]
    assert "UV_TORCH_BACKEND" not in environments[1]
    assert environments[2]["UV_TORCH_BACKEND"] == "cpu"
    assert environments[2]["UV_EXCLUDE_NEWER"] == "2024-06-01T00:00:00Z"
