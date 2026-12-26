"""OpenEnv environment around RepairEnv. Requires the "openenv" extra.

`server/app.py` serves it; `repairgym.client.RepairGymEnv` talks to it.
"""

import json
import os
import uuid
from collections.abc import Callable
from importlib import resources
from pathlib import Path
from typing import Any, Literal

from openenv.core.env_server import Action, Environment, Observation, State

from repairgym import grading, sandbox
from repairgym.env import MAX_SEARCHES, MAX_STEPS, RepairEnv
from repairgym.exa import Exa

STRICT_LEVELS = ("constraints", "imports")


class RepairAction(Action):
    tool: Literal["shell", "search", "try_recipe", "submit"]
    command: str = ""
    query: str = ""
    recipe: dict[str, Any] = {}


class RepairObservation(Observation):
    text: str = ""


class RepairState(State):
    repo_url: str = ""


def data_file(name: str) -> str:
    """A result file, from the installed package or else from the source tree."""
    packaged = resources.files("repairgym") / "data" / name
    if packaged.is_file():
        return packaged.read_text()
    return (Path(__file__).parents[2] / "results" / "repair" / name).read_text()


def load_tasks() -> list[dict]:
    return [json.loads(line) for line in data_file("tasks.jsonl").splitlines() if line.strip()]


class OpenRepairEnv(Environment[RepairAction, RepairObservation, RepairState]):
    """With `strict`, a passing recipe earns the reward only if it also keeps the authors'
    declared versions and installs reviewed packages (see repairgym.grading)."""

    SUPPORTS_CONCURRENT_SESSIONS = True

    def __init__(
        self,
        make_env: Callable[[], RepairEnv],
        tasks: list[dict],
        evidence: dict | None = None,
        strict: bool = False,
    ):
        super().__init__()
        if strict and not evidence:
            raise ValueError("strict grading needs the evidence file")
        self.env = make_env()
        self.tasks = tasks
        self.evidence = evidence
        self.strict = strict
        self._state = RepairState()

    def reset(
        self,
        seed: int | None = None,
        episode_id: str | None = None,
        task_id: str | None = None,
        **kwargs: Any,
    ) -> RepairObservation:
        """`task_id` is the repository's "owner/name"; without it the seed picks a task."""
        if task_id is None:
            task = self.tasks[(seed or 0) % len(self.tasks)]
        else:
            matches = [t for t in self.tasks if t["repo_url"].endswith(f"github.com/{task_id}")]
            if not matches:
                raise ValueError(f"unknown task: {task_id}")
            task = matches[0]
        observation = self.env.reset(task)
        self._state = RepairState(
            episode_id=episode_id or str(uuid.uuid4()), repo_url=task["repo_url"]
        )
        return RepairObservation(text=observation.text, done=False, reward=0.0)

    def step(
        self, action: RepairAction, timeout_s: float | None = None, **kwargs: Any
    ) -> RepairObservation:
        value = {
            "shell": action.command,
            "search": action.query,
            "try_recipe": action.recipe,
            "submit": action.recipe,
        }
        observation = getattr(self.env, action.tool)(value[action.tool])
        self._state.step_count = self.env.steps
        reward, metadata = observation.reward, {}
        if observation.result:
            grade = observation.result
            metadata = {"outcome": grade["outcome"], "reason": grade.get("reason")}
            if self.evidence and reward:
                assessed = grading.assess(
                    {
                        "repo_url": self._state.repo_url,
                        "model": "",
                        "search": False,
                        "recipe": action.recipe,
                        "grade": grade,
                    },
                    self.evidence,
                )
                metadata |= {"level": assessed["level"], "why": assessed["why"]}
                if self.strict and assessed["level"] not in STRICT_LEVELS:
                    reward = 0.0
        return RepairObservation(
            text=observation.text, done=observation.done, reward=reward, metadata=metadata
        )

    @property
    def state(self) -> RepairState:
        return self._state

    def close(self) -> None:
        self.env.close()


def server_env() -> OpenRepairEnv:
    """One environment per session, configured from environment variables."""
    template = os.environ.get("REPAIRGYM_TEMPLATE", sandbox.TEMPLATE)
    search = Exa() if os.environ.get("EXA_API_KEY") else None
    max_steps = int(os.environ.get("REPAIRGYM_MAX_STEPS", MAX_STEPS))
    return OpenRepairEnv(
        lambda: RepairEnv(lambda: sandbox.E2BSandbox(template), search, max_steps, MAX_SEARCHES),
        load_tasks(),
        json.loads(data_file("evidence.json")),
        strict=os.environ.get("REPAIRGYM_STRICT") == "1",
    )
