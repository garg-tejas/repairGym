import pytest
from conftest import Sandboxes

from repairgym.env import RepairEnv

pytest.importorskip("openenv")

from fastapi.testclient import TestClient  # noqa: E402
from openenv.core.env_server import create_app  # noqa: E402

from repairgym import openenv_env  # noqa: E402
from repairgym.openenv_env import (  # noqa: E402
    OpenRepairEnv,
    RepairAction,
    RepairObservation,
    RepairState,
)

GRADE = {"outcome": "imports", "reason": None, "commit": "abc123", "versions": {}, "log": ""}


def test_openenv_episode(task):
    env = OpenRepairEnv(lambda: RepairEnv(Sandboxes(GRADE)), [task])
    assert not env.reset().done
    assert env.step(RepairAction(tool="shell", command="ls")).text.startswith("exit code 0")
    final = env.step(RepairAction(tool="submit", recipe={}))
    assert (final.done, final.reward, env.state.step_count) == (True, 1.0, 2)
    assert env.state.repo_url == task["repo_url"]


def test_strict_reward_needs_the_declared_versions_to_hold(task):
    grade = GRADE | {"versions": {"torch": "2.0.0"}}
    evidence = {
        "constraints": {task["repo_url"]: {"torch": ["==1.0.0"]}},
        "unreleased": [],
        "packages": {"torch": {"verdict": "intended"}},
    }
    rewards = []
    for strict in (False, True):
        env = OpenRepairEnv(lambda: RepairEnv(Sandboxes(grade)), [task], evidence, strict=strict)
        env.reset()
        final = env.step(RepairAction(tool="submit", recipe={}))
        rewards.append(final.reward)
        assert final.metadata["level"] == "identity"
    assert rewards == [1.0, 0.0]


def test_the_shipped_tasks_and_evidence_load():
    tasks = openenv_env.load_tasks()
    assert len(tasks) == 50
    constraints = openenv_env.json.loads(openenv_env.data_file("evidence.json"))["constraints"]
    assert {t["repo_url"] for t in tasks} == set(constraints)


def test_a_session_over_the_websocket(task):
    app = create_app(
        lambda: OpenRepairEnv(lambda: RepairEnv(Sandboxes(GRADE)), [task]),
        RepairAction,
        RepairObservation,
        state_cls=RepairState,
        env_name="repairgym",
    )
    with TestClient(app).websocket_connect("/ws") as socket:
        socket.send_json({"type": "reset", "data": {"seed": 0}})
        assert "Repository:" in socket.receive_json()["data"]["observation"]["text"]
        socket.send_json({"type": "step", "data": {"tool": "submit", "recipe": {}}})
        assert socket.receive_json()["data"]["reward"] == 1.0
