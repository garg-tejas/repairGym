"""Repair environment: an agent explores a failing repository and submits an install recipe.

The reward comes only from running the standard check in a fresh sandbox, at the same commit,
with the submitted recipe. Nothing the agent does to its own sandbox reaches the grader.
"""

import shlex
from dataclasses import dataclass
from pathlib import Path

from repairgym import check, sandbox
from repairgym.exa import Exa

SUCCESS = {"imports", "deps_installed"}
REPAIRABLE = {"install_failed", "import_failed"}
MAX_STEPS = 30
COMMAND_TIMEOUT = 600
OUTPUT_CHARS = 4000
REPO_DIR = "/tmp/task"

INSTRUCTIONS = """\
A research code repository fails to install or import. Find an install recipe that fixes it.
The repository is cloned at {repo_dir} in your sandbox. /tmp/check.py is the check that
grades you; you can try a recipe with `python3 /tmp/check.py SPEC.json`, where SPEC.json holds
{{"repo_url": ..., "commit": ..., "recipe": ..., "workdir": "/tmp/try"}}.

Submit a recipe, a JSON object with any of these fields:
  python              Python version, for example "3.9"
  apt                 Debian package names
  pre_install         requirements installed before the others (for build dependencies)
  extra               additional requirements
  overrides           requirements that replace the repository's version pins
  build_constraints   version limits for packages used to build other packages
  no_build_isolation  true to build against what is already installed
Requirements are PyPI names with optional versions. URLs, paths and markers are rejected.
The repository's files are never changed: every declared dependency must still be installed and
its package must import from the repository. You have {max_steps} steps.

Repository: {repo_url}
Commit: {commit}
Outcome: {outcome} ({reason})
Log tail:
{log}
"""


@dataclass
class Observation:
    text: str
    done: bool = False
    reward: float = 0.0
    result: dict | None = None


class RepairEnv:
    def __init__(
        self,
        factory: sandbox.Factory,
        search: Exa | None = None,
        max_steps: int = MAX_STEPS,
    ):
        self.factory = factory
        self.search_client = search
        self.max_steps = max_steps
        self.task: dict | None = None
        self.box: sandbox.Sandbox | None = None
        self.steps = 0
        self.done = True

    def reset(self, task: dict) -> Observation:
        """A task is an audit record: repo_url, commit, outcome, reason and log."""
        if task["outcome"] not in REPAIRABLE:
            raise ValueError(f"nothing to repair: outcome is {task['outcome']}")
        self.close()
        self.task, self.steps, self.done = task, 0, True
        box = self.box = sandbox.start(self.factory)
        try:
            box.write(sandbox.SCRIPT_PATH, Path(check.__file__).read_text())
            url, commit = task["repo_url"], task["commit"]
            code, output = box.run(
                f"set -e; git clone -q {shlex.quote(url)} {REPO_DIR}; cd {REPO_DIR}; "
                f"git fetch -q --depth 1 origin {shlex.quote(commit)}; "
                f"git checkout -q {shlex.quote(commit)}",
                COMMAND_TIMEOUT,
            )
            if code != 0:
                raise RuntimeError(f"could not prepare the repository: {output[-500:]}")
        except BaseException:
            self.close()
            raise
        self.done = False
        return Observation(INSTRUCTIONS.format(max_steps=self.max_steps, repo_dir=REPO_DIR, **task))

    def shell(self, command: str) -> Observation:
        self._spend_step()
        code, output = self.box.run(command, COMMAND_TIMEOUT)
        return self._observe(f"exit code {code}\n{output[-OUTPUT_CHARS:]}")

    def search(self, query: str) -> Observation:
        self._spend_step()
        if not self.search_client:
            return self._observe("Search is not available in this episode.")
        results = self.search_client.search(query, contents={"text": {"maxCharacters": 1200}})
        text = "\n\n".join(f"{r.get('title')}\n{r['url']}\n{r.get('text', '')}" for r in results)
        return self._observe(text[:OUTPUT_CHARS] or "No results.")

    def submit(self, recipe: dict) -> Observation:
        """Grade a recipe. A malformed one costs a step and can be corrected."""
        self._spend_step()
        try:
            check.validate_recipe(recipe)
        except ValueError as error:
            return self._observe(f"Rejected: {error}")
        self.close()
        spec = {"repo_url": self.task["repo_url"], "commit": self.task["commit"], "recipe": recipe}
        with sandbox.opened(self.factory) as grader:
            result = sandbox.run_check(grader, spec)
        reward = float(result["outcome"] in SUCCESS and result["commit"] == self.task["commit"])
        return Observation(f"Graded: {result['outcome']}", True, reward, result)

    def invalid(self, message: str) -> Observation:
        """An action that could not be carried out still costs a step."""
        self._spend_step()
        return self._observe(message)

    def close(self) -> None:
        if self.box:
            sandbox.close(self.box)
            self.box = None

    def _spend_step(self) -> None:
        if self.done or self.steps >= self.max_steps:
            raise RuntimeError("the episode is over; call reset")
        self.steps += 1

    def _observe(self, text: str) -> Observation:
        self.done = self.steps >= self.max_steps
        if self.done:
            self.close()
        return Observation(text, self.done)
