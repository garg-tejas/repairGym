import pytest
from conftest import Sandboxes

from repairgym.env import RepairEnv

pytest.importorskip("openenv")

from repairgym.openenv_env import OpenRepairEnv, RepairAction  # noqa: E402


def test_openenv_episode(task):
    grade = {"outcome": "imports", "reason": None, "commit": "abc123"}
    factory = Sandboxes(grade)
    env = OpenRepairEnv(lambda: RepairEnv(factory), [task])
    assert not env.reset().done
    assert env.step(RepairAction(tool="shell", command="ls")).text.startswith("exit code 0")
    final = env.step(RepairAction(tool="submit", recipe={}))
    assert (final.done, final.reward, env.state.step_count) == (True, 1.0, 2)
    assert env.state.repo_url == task["repo_url"]
