import json
import threading
from collections import Counter

import httpx
import pytest
from conftest import FakeSandbox, Sandboxes

from repairgym import agent, check, records, repeats, sandbox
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
            *[("shell", {"command": "ls"})] * 3,
            ("shell", {"cmd": "ls"}),
        ),
        task,
        Counter(),
    )
    assert episode["reward"] == 0.0 and episode["steps"] == 4
    replies = [m["content"] for m in episode["transcript"] if m["role"] == "tool"]
    assert replies[0].startswith("Rejected") and "Invalid tool call" in replies[1]
    assert replies[3].startswith("Refused: the last step is kept for `submit`.")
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
    assert "kept for `submit`" in observation.text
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
    reply = model([], [agent.SHELL])
    assert reply.pop("raw") == {"message": {"content": "hi"}, "finish_reason": None, "usage": {}}
    assert reply == {"content": "hi", "usage": {}}


def test_runs_are_kept_apart_and_stop_without_credit(tmp_path, task):
    path = tmp_path / "episodes.jsonl"

    def go(model, number, tasks):
        agent.run_repairs(
            tasks,
            [(model, "m", False)],
            path,
            lambda search: RepairEnv(Sandboxes(GRADE)),
            agent.Budget(1, 1, 1),
            log=lambda line: None,
            run=number,
        )
        return records.read(path)

    def broke(messages, tools):
        raise agent.OutOfCredit("pay")

    submit = ("submit", {"recipe": {}})
    go(scripted(submit), 1, [task])
    assert [e["run"] for e in go(scripted(submit), 2, [task])] == [1, 2]
    tasks = [task | {"repo_url": str(n)} for n in range(3)]
    assert len(go(broke, 3, tasks)) == 3


def test_the_anthropic_client_speaks_the_messages_api(task):
    replies = [
        [
            {"type": "thinking", "thinking": "", "signature": "s"},
            {"type": "tool_use", "id": "a", "name": "shell", "input": {"command": "ls"}},
            {"type": "tool_use", "id": "b", "name": "shell", "input": {"command": "pwd"}},
        ],
        [{"type": "tool_use", "id": "c", "name": "submit", "input": {"recipe": {}}}],
    ]
    seen = []

    def handler(request):
        assert request.headers["x-api-key"] == "key"
        seen.append(json.loads(request.content))
        usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000}
        return httpx.Response(200, json={"content": replies[len(seen) - 1], "usage": usage})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    model = agent.AnthropicModel("claude-haiku-5-5", client, key="key")
    usage = Counter()
    episode = agent.run_episode(RepairEnv(Sandboxes(GRADE)), model, task, usage)
    assert episode["reward"] == 1.0 and episode["recipe"] == {}
    assert seen[0]["tools"][0]["input_schema"]["required"] == ["command"]
    _, assistant, results = seen[1]["messages"]
    assert assistant["content"] == replies[0]
    assert [r["tool_use_id"] for r in results["content"]] == ["a", "b"]
    # Both requests are over the long prompt threshold.
    assert usage["usd_model"] == pytest.approx(2 * 5 * (0.10 + 0.50))


def test_the_openai_client_returns_reasoning_with_the_next_request(task):
    call = {"type": "function_call", "call_id": "a", "name": "shell", "arguments": "{oops"}
    reasoning = {"type": "reasoning", "encrypted_content": "x"}
    submit = call | {"call_id": "b", "name": "submit", "arguments": '{"recipe": {}}'}
    replies = [[reasoning, call], [submit]]
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"output": replies[len(seen) - 1], "usage": {}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    model = agent.OpenAIModel("gpt-6-luna", client, key="key")
    episode = agent.run_episode(RepairEnv(Sandboxes(GRADE)), model, task, Counter())
    assert episode["reward"] == 1.0
    assert seen[1]["input"][1:3] == [reasoning, call | {"arguments": "{}"}]
    assert seen[1]["input"][3]["type"] == "function_call_output"


def test_the_check_is_written_elsewhere_if_its_file_cannot_be_replaced():
    class Stuck(FakeSandbox):
        def write(self, path, text):
            if path in (sandbox.SCRIPT_PATH, sandbox.SPEC_PATH):
                raise OSError("permission denied")
            super().write(path, text)

        def run(self, command, timeout):
            self.commands.append(command)
            return 0, f"{check.RESULT_MARKER}{json.dumps(GRADE)}"

    box = Stuck()
    assert sandbox.run_check(box, {}) == GRADE
    script, spec = box.files
    assert box.commands == [f"python3 {script} {spec}"] and script.endswith(".py")


def test_failed_attempts_are_moved_out_and_unscored_tasks_count_as_not_repaired(tmp_path):
    row = {"model": "m", "run": 2, "repo_url": "a", "error": None, "usage": {}}
    lines = [json.dumps(row) + "\n", json.dumps(row | {"repo_url": "b", "error": "429"}) + "\n"]
    (tmp_path / "episodes.jsonl").write_text("".join(lines))
    repeats.split(tmp_path)
    assert (tmp_path / "episodes.jsonl").read_text() == lines[0]
    assert (tmp_path / "errors.jsonl").read_text() == lines[1]

    tasks = [{"repo_url": "a"}, {"repo_url": "b"}]
    grades = [{"model": "m", "run": 2, "repo_url": "a", "level": "check"}]
    assert repeats.summary(tasks, [row], grades)[0]["runs"] == []
    missing = [{"model": "m", "run": 2, "repo_url": "b"}]
    assert repeats.summary(tasks, [row], grades, missing)[0]["counts"][0] == [1]


def test_a_numeric_python_in_a_recipe_keeps_its_digits():
    assert agent.arguments_json('{"recipe": {"python": 3.10}}') == {"recipe": {"python": "3.10"}}


def test_a_lost_connection_is_not_reported_as_a_time_limit():
    from e2b import TimeoutException

    class Commands:
        def run(self, command, timeout):
            raise TimeoutException("request timed out")

    box = sandbox.E2BSandbox.__new__(sandbox.E2BSandbox)
    box._sandbox = type("Client", (), {"commands": Commands()})()
    with pytest.raises(TimeoutException):
        box.run("true", 60)
    # Once the command has had its time, it is a time limit.
    assert box.run("true", 0)[0] == 124


def test_a_stream_that_never_ends_is_given_up_on(monkeypatch):
    from e2b import TimeoutException

    ended, killed = threading.Event(), threading.Event()

    class Commands:
        def run(self, command, timeout):
            ended.wait()

    monkeypatch.setattr(sandbox, "STALL_SECONDS", 0.1)
    box = sandbox.E2BSandbox.__new__(sandbox.E2BSandbox)
    box._sandbox = type("Client", (), {"commands": Commands(), "kill": lambda self: killed.set()})()
    with pytest.raises(TimeoutException):
        box.run("true", 0)
    assert killed.wait(1)
    ended.set()


def test_a_recipe_in_plain_text_is_found():
    text = 'Recipe:\n```json\n{"python": 3.10, "overrides": ["numpy<2"]}\n```'
    assert agent.plain_text_recipe(text) == {"python": "3.10", "overrides": ["numpy<2"]}
    wrapped = '{"submit": {"recipe": {"python": "3.9"}}}'
    assert agent.plain_text_recipe(wrapped) == {"python": "3.9"}
    assert agent.plain_text_recipe("I cannot fix it. {} {'a': 1} {\"a\": 1}") is None


def test_a_last_reply_in_plain_text_is_graded_when_the_steps_run_out(task):
    env = RepairEnv(Sandboxes(GRADE), max_steps=1)

    def model(messages, tools):
        return {"content": '{"recipe": {"extra": ["einops"]}}'}

    record = agent.run_episode(env, model, task, Counter())
    assert record["from_text"] and record["recipe"] == {"extra": ["einops"]}
    assert record["grade"]["outcome"] == "imports" and record["steps"] == 1


def test_raw_replies_and_finish_reasons_are_saved_without_addresses(tmp_path, task):
    def model(messages, tools):
        raw = {"finish_reason": "length", "message": {"content": None, "reasoning": "a@b.org"}}
        return {"content": None, "raw": raw}

    path = tmp_path / "episodes.jsonl"
    agent.run_repairs(
        [task],
        [(model, "m", False)],
        path,
        lambda search: RepairEnv(Sandboxes(GRADE), max_steps=1),
        agent.Budget(1, 1, 1),
        log=lambda line: None,
    )
    saved = json.loads((tmp_path / "raw.jsonl").read_text())["replies"][0]
    assert saved["finish_reason"] == "length" and saved["message"]["reasoning"] == "<email>"


def test_the_last_step_is_kept_for_a_submission(task):
    env = RepairEnv(Sandboxes(GRADE), max_steps=2)
    env.reset(task)
    env.shell("ls")
    for refused in (env.shell("ls"), env.invalid("Reply with a tool call."), env.submit({"x": 1})):
        assert "Refused" in refused.text and not refused.done and env.steps == 1
    assert env.submit({}).reward == 1.0 and env.steps == 2


def test_a_model_that_never_submits_still_finishes(task):
    env = RepairEnv(Sandboxes(GRADE), max_steps=2)
    env.reset(task)
    observations = [env.shell("ls") for _ in range(5)]
    assert [o.done for o in observations] == [False] * 4 + [True]


def test_long_output_keeps_both_ends_and_says_what_is_missing():
    text = "a" * 100 + "b" * 1000 + "c" * 300
    clipped = check.clip(text, 400)
    assert clipped.startswith("a" * 100) and clipped.endswith("c" * 300)
    assert "1000 characters left out" in clipped and check.clip("short", 400) == "short"


def test_recipe_tools_say_what_each_field_holds():
    for tool in (agent.TRY, agent.SUBMIT):
        fields = tool["function"]["parameters"]["properties"]["recipe"]["properties"]
        assert set(fields) == {*check.RECIPE_LISTS, "python", "no_build_isolation"}
        assert all(fields[name]["type"] == "array" for name in check.RECIPE_LISTS)


def test_a_cut_off_reply_is_named_as_such(task):
    replies = iter([{"content": None, "truncated": True}])

    def model(messages, tools):
        return next(replies, {"content": "done"})

    episode = agent.run_episode(RepairEnv(Sandboxes(GRADE), max_steps=3), model, task, Counter())
    assert episode["transcript"][1]["content"].startswith("Your reply was cut off")


def test_every_client_asks_for_the_same_effort_and_cap():
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        if "responses" in request.url.path:
            return httpx.Response(200, json={"output": [], "usage": {}})
        if "messages" in request.url.path:
            return httpx.Response(200, json={"content": [], "usage": {}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    user = [{"role": "user", "content": "x"}]
    agent.HuggingFaceModel("org/model", client, token="t")(user, [agent.SHELL])
    agent.OpenAIModel("gpt-6-luna", client, key="k")(user, [agent.SHELL])
    agent.AnthropicModel("claude-haiku-5-5", client, key="k")(user, [agent.SHELL])
    hf, openai, anthropic = sent
    assert hf["reasoning_effort"] == openai["reasoning"]["effort"] == "medium"
    assert anthropic["output_config"] == {"effort": "medium"}
    assert hf["max_tokens"] == openai["max_output_tokens"] == anthropic["max_tokens"] == 8192
