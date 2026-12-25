import json
import subprocess
from pathlib import Path

import pytest

from repairgym import check


def make_repo(root: Path, files: dict[str, str]) -> Path:
    """A committed git repository that can be cloned without a network."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    for command in (
        ["init", "-q"],
        ["add", "-A"],
        [
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@t",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "fixture",
            "--allow-empty",
        ],
    ):
        subprocess.run(["git", "-C", str(root), *command], check=True)
    return root


class FakeSandbox:
    """Answers the check with a fixed result and records what was asked of it."""

    def __init__(self, result: dict | None = None):
        self.result = result
        self.commands: list[str] = []
        self.files: dict[str, str] = {}
        self.killed = False

    def run(self, command: str, timeout: int) -> tuple[int, str]:
        assert not self.killed
        self.commands.append(command)
        if command.startswith("python3 /tmp/check.py"):
            if self.result is None:
                return 1, "sandbox exploded"
            return 0, f"noise\n{check.RESULT_MARKER}{json.dumps(self.result)}\n"
        return 0, "ok"

    def write(self, path: str, text: str) -> None:
        self.files[path] = text

    def kill(self) -> None:
        self.killed = True


class Sandboxes:
    """A factory that hands out fake sandboxes and keeps them for inspection."""

    def __init__(self, result: dict | None = None):
        self.result = result
        self.created: list[FakeSandbox] = []

    def __call__(self) -> FakeSandbox:
        self.created.append(FakeSandbox(self.result))
        return self.created[-1]


@pytest.fixture
def task() -> dict:
    return {
        "repo_url": "https://github.com/lab/method",
        "commit": "abc123",
        "outcome": "install_failed",
        "reason": "build_failure",
        "log": "error: {braces} in a log",
    }
