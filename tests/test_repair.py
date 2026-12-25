import json

import httpx
import pytest
from conftest import Sandboxes

from repairgym import agent, records
from repairgym.env import RepairEnv

GRADE = {"outcome": "imports", "reason": None, "commit": "abc123", "modules": ["method"]}


class Search:
    def search(self, query, **options):
        return [{"title": "Fix", "url": "https://x.test", "text": f"about {query}"}]


def scripted(*calls):
    replies = list(calls)

    def model(messages, tools):
        name, arguments = replies.pop(0)
        call = {
            "id": str(len(messages)),
            "function": {"name": name, "arguments": json.dumps(arguments)},
        }
        return {"role": "assistant", "tool_calls": [call]}

    return model


def test_the_reward_comes_from_a_fresh_sandbox_with_only_the_recipe(task):
    factory = Sandboxes(GRADE)
    env = RepairEnv(factory)
    episode = agent.run_episode(
        env,
        scripted(
            ("shell", {"command": "rm -rf /tmp/task/src && echo stub"}),
            ("submit", {"recipe": {"extra": ["numpy"]}}),
        ),
        task,
    )
    assert episode["reward"] == 1.0 and episode["steps"] == 2
    exploration, grader = factory.created
    assert exploration.killed and grader.killed
    assert len(grader.commands) == 1, "the grader runs the check and nothing the agent ran"
    spec = json.loads(grader.files["/tmp/spec.json"])
    assert spec == {
        "repo_url": task["repo_url"],
        "commit": task["commit"],
        "recipe": {"extra": ["numpy"]},
    }


@pytest.mark.parametrize(
    "grade",
    [GRADE | {"outcome": "import_failed"}, GRADE | {"commit": "another"}],
)
def test_no_reward_unless_the_same_commit_passes(task, grade):
    episode = agent.run_episode(
        RepairEnv(Sandboxes(grade)), scripted(("submit", {"recipe": {}})), task
    )
    assert episode["reward"] == 0.0


def test_bad_calls_cost_steps_until_the_episode_ends(task):
    factory = Sandboxes(GRADE)
    env = RepairEnv(factory, max_steps=4)
    episode = agent.run_episode(
        env,
        scripted(
            ("submit", {"recipe": {"extra": ["./stub"]}}),
            ("delete", {}),
            ("shell", {"cmd": "ls"}),
            ("search", {"query": "help"}),
        ),
        task,
    )
    assert episode["reward"] == 0.0 and episode["steps"] == 4
    replies = [m["content"] for m in episode["messages"] if m["role"] == "tool"]
    assert replies[0].startswith("Rejected") and "Invalid tool call" in replies[1]
    assert replies[3] == "Search is not available in this episode."
    assert len(factory.created) == 1 and factory.created[0].killed
    with pytest.raises(RuntimeError):
        env.shell("ls")


def test_only_failures_are_tasks(task):
    with pytest.raises(ValueError):
        RepairEnv(Sandboxes()).reset(task | {"outcome": "imports"})


def test_search_is_offered_only_when_enabled(task):
    offered = []

    def model(messages, tools):
        offered.append([t["function"]["name"] for t in tools])
        return scripted(("submit", {"recipe": {}}))(messages, tools)

    for search in (None, Search()):
        agent.run_episode(RepairEnv(Sandboxes(GRADE), search), model, task)
    assert offered == [["shell", "submit"], ["shell", "search", "submit"]]


def test_runs_resume_and_retry_model_errors(tmp_path, task):
    path = tmp_path / "episodes.jsonl"

    def failing(messages, tools):
        raise httpx.ConnectError("down")

    def run(model):
        agent.run_repairs(
            [task, task | {"outcome": "imports", "repo_url": "other"}],
            path,
            lambda: RepairEnv(Sandboxes(GRADE)),
            model,
            "m",
            log=lambda line: None,
        )

    run(failing)
    run(scripted(("submit", {"recipe": {}})))
    run(failing)
    assert [(e["reward"], e["error"] is None) for e in records.read(path)] == [
        (0.0, False),
        (1.0, True),
    ]


def test_the_model_client_sends_an_openai_style_request():
    def handler(request):
        body = json.loads(request.content)
        assert request.headers["authorization"] == "Bearer token"
        assert body["model"] == "org/model" and body["tools"] == [agent.SHELL]
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    model = agent.HuggingFaceModel("org/model", client, token="token")
    assert model([], [agent.SHELL]) == {"content": "hi"}
