"""OpenEnv interface to RepairEnv. Requires the "openenv" extra."""

import uuid
from collections.abc import Callable
from typing import Any, Literal

from openenv.core.env_server import Action, Environment, Observation, State

from repairgym.env import RepairEnv


class RepairAction(Action):
    tool: Literal["shell", "search", "try_recipe", "submit"]
    command: str = ""
    query: str = ""
    recipe: dict[str, Any] = {}


class RepairObservation(Observation):
    text: str = ""


class RepairState(State):
    repo_url: str = ""


class OpenRepairEnv(Environment[RepairAction, RepairObservation, RepairState]):
    def __init__(self, make_env: Callable[[], RepairEnv], tasks: list[dict]):
        super().__init__()
        self.env = make_env()
        self.tasks = tasks
        self._state = RepairState()

    def reset(
        self, seed: int | None = None, episode_id: str | None = None, **kwargs: Any
    ) -> RepairObservation:
        task = self.tasks[(seed or 0) % len(self.tasks)]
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
        return RepairObservation(
            text=observation.text, done=observation.done, reward=observation.reward
        )

    @property
    def state(self) -> RepairState:
        return self._state

    def close(self) -> None:
        self.env.close()
