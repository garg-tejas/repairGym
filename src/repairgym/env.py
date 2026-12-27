"""Repair environment: an agent explores a failing repository and submits an install recipe.

The reward comes only from running the standard check in a fresh sandbox, at the same commit,
with the submitted recipe. Nothing the agent does to its own sandbox reaches the grader.
"""

import shlex
from dataclasses import dataclass

from repairgym import check, sandbox
from repairgym.exa import Exa

SUCCESS = {"imports", "deps_installed"}
REPAIRABLE = {"install_failed", "import_failed"}
MAX_STEPS = 15
MAX_SEARCHES = 2
COMMAND_TIMEOUT = 420
# A recipe can take far longer to check than any other command; the grader allows it 2700 seconds.
TRY_TIMEOUT = 1500
OUTPUT_CHARS = 8000
# How often the last step refuses anything but a submission before it is used up.
FINAL_REFUSALS = 3
REPO_DIR = "/tmp/task"

INSTRUCTIONS = """\
A research code repository fails to install or import. Find an install recipe that fixes it.
The repository is cloned at {repo_dir} in your sandbox.

A recipe is a JSON object with any of these fields:
  python              Python version, for example "3.9"
  apt                 Debian package names
  pre_install         requirements installed before the others (for build dependencies)
  extra               additional requirements
  overrides           requirements that replace the repository's version pins
  build_constraints   version limits for packages used to build other packages
  no_build_isolation  true to build against what is already installed
Requirements are PyPI names with optional versions. URLs, paths and markers are rejected.

How a recipe is checked: apt packages are installed, `uv venv` is created (the recipe's Python,
else the repository's, else 3.11), then `pre_install`, then one `uv pip install` of the
repository's requirements files and the repository itself (editable) plus `extra`, using CPU
builds of PyTorch. Every declared dependency must end up installed and the package must import
from the repository. The repository's files are never changed.

Use `try_recipe` to run that check in your sandbox and see where it fails, then `submit` the
recipe for grading in a fresh sandbox. You have {max_steps} steps. Each tool call uses one, and
the last one is kept for `submit`. Only a submitted recipe can earn the reward, and only one can
be submitted.{search_note}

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
        max_searches: int = MAX_SEARCHES,
    ):
        self.factory = factory
        self.search_client = search
        self.max_steps = max_steps
        self.max_searches = max_searches
        self.searches = 0
        self.refusals = 0
        self.task: dict | None = None
        self.box: sandbox.Sandbox | None = None
        self.steps = 0
        self.done = True

    def reset(self, task: dict) -> Observation:
        """A task is an audit record: repo_url, commit, outcome, reason and log."""
        if task["outcome"] not in REPAIRABLE:
            raise ValueError(f"nothing to repair: outcome is {task['outcome']}")
        self.close()
        self.task, self.steps, self.searches, self.done = task, 0, 0, True
        self.refusals = 0
        box = self.box = sandbox.start(self.factory)
        try:
            url, commit = task["repo_url"], task["commit"]
            code, output = box.run(
                f"set -e; git clone -q {shlex.quote(url)} {REPO_DIR}; cd {REPO_DIR}; "
                f"git fetch -q --depth 1 origin {shlex.quote(commit)}; "
                f"git checkout -q {shlex.quote(commit)}; "
                "git submodule update -q --init --recursive --depth 1 || true",
                COMMAND_TIMEOUT,
            )
            if code != 0:
                raise RuntimeError(f"could not prepare the repository: {output[-500:]}")
        except BaseException:
            self.close()
            raise
        self.done = False
        note = f" You may search {self.max_searches} times." if self.search_client else ""
        fields = {"max_steps": self.max_steps, "repo_dir": REPO_DIR, "search_note": note}
        return Observation(INSTRUCTIONS.format(**fields, **task))

    def shell(self, command: str) -> Observation:
        if refused := self._refused():
            return refused
        self._spend_step()
        code, output = self.box.run(command, COMMAND_TIMEOUT)
        return self._observe(f"exit code {code}\n{check.clip(output, OUTPUT_CHARS)}")

    def search(self, query: str) -> Observation:
        if refused := self._refused():
            return refused
        self._spend_step()
        if not self.search_client:
            return self._observe("Search is not available in this episode.")
        if self.searches >= self.max_searches:
            return self._observe("No searches left.")
        self.searches += 1
        results = self.search_client.search(
            query, num_results=3, contents={"text": {"maxCharacters": 1200}}
        )
        text = "\n\n".join(f"{r.get('title')}\n{r['url']}\n{r.get('text', '')}" for r in results)
        return self._observe(text[:OUTPUT_CHARS] or "No results.")

    def try_recipe(self, recipe: dict) -> Observation:
        """Run the check on a recipe in the exploration sandbox. This earns no reward."""
        if refused := self._refused():
            return refused
        self._spend_step()
        try:
            check.validate_recipe(recipe)
            result = sandbox.run_check(self.box, self._spec(recipe), TRY_TIMEOUT)
        except ValueError as error:
            return self._observe(f"Rejected: {error}")
        except RuntimeError as error:
            # What an unfinished check left running would slow or break the next command.
            self.box.run("sudo pkill -9 -f '[/]tmp/repairgym|[/]tmp/check'; true", 60)
            return self._observe(check.clip(str(error), OUTPUT_CHARS))
        outcome = f"{result['outcome']} ({result['reason']})"
        return self._observe(f"{outcome}\n{check.clip(result['log'], OUTPUT_CHARS)}")

    def submit(self, recipe: dict) -> Observation:
        """Grade a recipe. A malformed one can be corrected."""
        try:
            check.validate_recipe(recipe)
        except ValueError as error:
            if refused := self._refused(f"Rejected: {error}"):
                return refused
            self._spend_step()
            return self._observe(f"Rejected: {error}")
        self._spend_step()
        return self.grade(recipe)

    def grade(self, recipe: dict) -> Observation:
        """Run a valid recipe in a fresh sandbox, which ends the episode. Costs no step."""
        self.done = True
        self.close()
        with sandbox.opened(self.factory) as grader:
            result = sandbox.run_check(grader, self._spec(recipe))
        reward = float(result["outcome"] in SUCCESS and result["commit"] == self.task["commit"])
        return Observation(f"Graded: {result['outcome']}", True, reward, result)

    def invalid(self, message: str) -> Observation:
        """An action that could not be carried out still costs a step."""
        if refused := self._refused(message):
            return refused
        self._spend_step()
        return self._observe(message)

    def close(self) -> None:
        if self.box:
            sandbox.close(self.box)
            self.box = None

    def _spec(self, recipe: dict) -> dict:
        repo = {"repo_url": self.task["repo_url"], "commit": self.task["commit"]}
        return repo | {"recipe": recipe}

    def _refused(self, why: str = "") -> Observation | None:
        """On the last step, turn down anything but a valid submission without using the step."""
        last = not self.done and self.max_steps - self.steps == 1
        if not last or self.refusals >= FINAL_REFUSALS:
            return None
        self.refusals += 1
        text = "Refused: the last step is kept for `submit`."
        return Observation(f"{why}\n{text}\n[steps left: 1]".lstrip())

    def _spend_step(self) -> None:
        if self.done or self.steps >= self.max_steps:
            raise RuntimeError("the episode is over; call reset")
        self.steps += 1

    def _observe(self, text: str) -> Observation:
        self.done = self.steps >= self.max_steps
        if self.done:
            self.close()
        left = self.max_steps - self.steps
        warning = " It is kept for `submit`: other calls are refused." if left == 1 else ""
        return Observation(f"{text}\n[steps left: {left}]{warning}", self.done)
