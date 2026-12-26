"""Client for a served RepairGym environment. Requires the "openenv" extra."""

from openenv.core import EnvClient
from openenv.core.client_types import StepResult

from repairgym.openenv_env import RepairAction, RepairObservation, RepairState


class RepairGymEnv(EnvClient[RepairAction, RepairObservation, RepairState]):
    """For example:

    with RepairGymEnv(base_url="http://localhost:8000", message_timeout_s=3000).sync() as env:
        first = env.reset(task_id="mengdi-li/vanilla-RLAIF-pipeline")
        result = env.step(RepairAction(tool="shell", command="cat /tmp/task/requirements.txt"))
    """

    def _step_payload(self, action: RepairAction) -> dict:
        return action.model_dump(exclude={"metadata"})

    def _parse_result(self, payload: dict) -> StepResult[RepairObservation]:
        observation = RepairObservation(
            text=payload.get("observation", {}).get("text", ""),
            done=payload.get("done", False),
            reward=payload.get("reward"),
            metadata=payload.get("metadata") or payload.get("observation", {}).get("metadata", {}),
        )
        return StepResult(
            observation=observation,
            reward=observation.reward,
            done=observation.done,
            metadata=observation.metadata,
        )

    def _parse_state(self, payload: dict) -> RepairState:
        return RepairState(**payload)
