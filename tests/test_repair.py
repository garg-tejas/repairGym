import json
from collections import Counter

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
        Counter(),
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
        RepairEnv(Sandboxes(grade)), scripted(("submit", {"recipe": {}})), task, Counter()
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
        Counter(),
    )
    assert episode["reward"] == 0.0 and episode["steps"] == 4
    replies = [m["content"] for m in episode["transcript"] if m["role"] == "tool"]
    assert replies[0].startswith("Rejected") and "Invalid tool call" in replies[1]
    assert replies[3].startswith("Search is not available in this episode.")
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
        agent.run_episode(RepairEnv(Sandboxes(GRADE), search), model, task, Counter())
    assert offered == [
        ["shell", "try_recipe", "submit"],
        ["shell", "search", "try_recipe", "submit"],
    ]


def run(tmp_path, task, model, tasks=None):
    agent.run_repairs(
        tasks or [task],
        [(model, "m", False)],
        tmp_path / "episodes.jsonl",
        lambda search: RepairEnv(Sandboxes(GRADE)),
        agent.Budget(1, 1, 1),
        log=lambda line: None,
    )
    return records.read(tmp_path / "episodes.jsonl")


def test_runs_resume_and_retry_model_errors(tmp_path, task):
    def failing(messages, tools):
        raise httpx.ConnectError("down")

    run(tmp_path, task, failing)
    run(tmp_path, task, scripted(("submit", {"recipe": {"extra": ["a"]}})))
    episodes = run(tmp_path, task, failing)
    assert [(e["reward"], e["error"] is None) for e in episodes] == [(0.0, False), (1.0, True)]
    assert episodes[1]["recipe"] == {"extra": ["a"]}


def test_a_run_stops_at_its_model_budget(tmp_path, task):
    def costly(messages, tools):
        return scripted(("submit", {"recipe": {}}))(messages, tools) | {"usage": {"cost": 0.6}}

    tasks = [task | {"repo_url": str(n)} for n in range(4)]
    episodes = run(tmp_path, task, costly, tasks)
    assert len(episodes) == 2 and episodes[0]["usage"]["usd_model"] == 0.6


def test_searches_are_limited(task):
    env = RepairEnv(Sandboxes(GRADE), Search(), max_searches=1)
    env.reset(task)
    assert "about a" in env.search("a").text
    assert env.search("b").text.startswith("No searches left.")


def test_trying_a_recipe_reports_the_failure_and_earns_nothing(task):
    sandboxes = Sandboxes(GRADE | {"outcome": "install_failed", "reason": "r", "log": "boom"})
    env = RepairEnv(sandboxes, max_steps=2)
    env.reset(task)
    observation = env.try_recipe({"extra": ["numpy"]})
    assert observation.text.startswith("install_failed (r)\nboom")
    assert "must be `submit`" in observation.text
    assert observation.reward == 0.0 and len(sandboxes.created) == 1


def test_transcripts_leave_out_email_addresses():
    content = "by a.b@uni.edu a@163.com, clone git@github.com:o/r, flash-attn@2.8.3.post5"
    kept = agent.transcript([{}, {"role": "tool", "content": content}])
    assert (
        kept[0]["content"] == "by <email> <email>, clone git@github.com:o/r, flash-attn@2.8.3.post5"
    )


def test_unparseable_tool_arguments_are_not_sent_back(task):
    reply = {"tool_calls": [{"id": "1", "function": {"name": "shell", "arguments": "{oops"}}]}
    assert agent.replayable(reply)["tool_calls"][0]["function"]["arguments"] == "{}"


def test_the_model_client_sends_an_openai_style_request():
    def handler(request):
        body = json.loads(request.content)
        assert request.headers["authorization"] == "Bearer token"
        assert body["model"] == "org/model" and body["tools"] == [agent.SHELL]
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    model = agent.HuggingFaceModel("org/model", client, token="token")
    assert model([], [agent.SHELL]) == {"content": "hi", "usage": {}}
