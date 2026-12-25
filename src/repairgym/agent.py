"""Drive a repair episode with a chat model that calls tools."""

import json
import os
import re
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import httpx

from repairgym import records, sandbox
from repairgym.env import Observation, RepairEnv
from repairgym.web import request

ENDPOINT = "https://router.huggingface.co/v1/chat/completions"
MAX_REPLY_TOKENS = 4000
# What a transcript keeps of each message; full tool output is rarely needed afterwards.
KEPT_CHARS = 1200
# List prices, used to stop a run before it exceeds its budget.
USD_PER_SEARCH = 0.007
USD_PER_SANDBOX_SECOND = 2 * 0.000014 + 4 * 0.0000045

# Takes the conversation and tool definitions, returns an OpenAI-style assistant message.
Model = Callable[[list[dict], list[dict]], dict]


def _tool(name: str, description: str, argument: str, kind: str) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {argument: {"type": kind}},
                "required": [argument],
            },
        },
    }


SHELL = _tool("shell", "Run a shell command in your sandbox.", "command", "string")
SEARCH = _tool("search", "Search the web.", "query", "string")
TRY = _tool("try_recipe", "Run the check on a recipe in your sandbox.", "recipe", "object")
SUBMIT = _tool("submit", "Submit your final install recipe for grading.", "recipe", "object")


class HuggingFaceModel:
    """Hugging Face Inference Providers through the OpenAI-compatible router.

    The name may end in ":provider" to pin who serves the model.
    """

    def __init__(self, name: str, client: httpx.Client | None = None, token: str | None = None):
        self.name = name
        self.token = token or os.environ["HF_TOKEN"]
        self.client = client or httpx.Client(timeout=300)

    def __call__(self, messages: list[dict], tools: list[dict]) -> dict:
        response = request(
            self.client,
            "POST",
            ENDPOINT,
            headers={"Authorization": f"Bearer {self.token}"},
            json={
                "model": self.name,
                "messages": messages,
                "tools": tools,
                "max_tokens": MAX_REPLY_TOKENS,
            },
        )
        if response.is_error:
            raise RuntimeError(
                f"model request failed: {response.status_code} {response.text[:300]}"
            )
        body = response.json()
        return body["choices"][0]["message"] | {"usage": body.get("usage") or {}}


def replayable(reply: dict) -> dict:
    """The parts of a reply that go back to the model. Unparseable arguments would be refused."""
    message = {"role": "assistant", "content": reply.get("content") or ""}
    if reply.get("reasoning_details"):
        message["reasoning_details"] = reply["reasoning_details"]
    calls = []
    for call in reply.get("tool_calls") or []:
        arguments = call["function"]["arguments"]
        try:
            json.loads(arguments)
        except (TypeError, json.JSONDecodeError):
            arguments = "{}"
        function = {"name": call["function"]["name"], "arguments": arguments}
        calls.append({"id": call["id"], "type": "function", "function": function})
    if calls:
        message["tool_calls"] = calls
    return message


# Repositories under repair carry their authors' addresses; records that get published should not.
EMAIL = re.compile(r"(?<![\w.+-])(?!git@)[\w.+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}(?![\w-])")


def redacted(text: str) -> str:
    return EMAIL.sub("<email>", text)


def transcript(messages: list[dict]) -> list[dict]:
    """A compact record: each tool call and the start of what came back."""
    kept = []
    for message in messages[1:]:
        content = redacted(str(message["content"]))[:KEPT_CHARS]
        entry = {"role": message["role"], "content": content}
        if message.get("tool_calls"):
            entry["calls"] = [
                [c["function"]["name"], redacted(c["function"]["arguments"])[:KEPT_CHARS]]
                for c in message["tool_calls"]
            ]
        kept.append(entry)
    return kept


def act(env: RepairEnv, name: str, arguments: str) -> Observation:
    """Apply one tool call. Malformed calls still cost a step, so a confused model terminates."""
    actions = {
        "shell": (env.shell, "command", str),
        "search": (env.search, "query", str),
        "try_recipe": (env.try_recipe, "recipe", dict),
        "submit": (env.submit, "recipe", dict),
    }
    try:
        method, key, kind = actions[name]
        value = json.loads(arguments)[key]
        if kind is dict and isinstance(value, str):
            value = json.loads(value)
        if not isinstance(value, kind):
            raise TypeError(f"{key} must be of type {kind.__name__}")
    except (KeyError, TypeError, json.JSONDecodeError) as error:
        return env.invalid(f"Invalid tool call: {error!r}")
    return method(value)


def run_episode(env: RepairEnv, model: Model, task: dict, usage: Counter) -> dict:
    """Play one episode. Spending is added to usage as it happens, so a crash still counts it."""
    observation = env.reset(task)
    tools = [SHELL, *([SEARCH] if env.search_client else []), TRY, SUBMIT]
    messages = [{"role": "user", "content": observation.text}]
    recipe = None
    try:
        while not observation.done:
            reply = model(messages, tools)
            spent = reply.pop("usage", {})
            usage["model_calls"] += 1
            usage["usd_model"] += spent.get("cost") or 0
            usage["prompt_tokens"] += spent.get("prompt_tokens") or 0
            usage["completion_tokens"] += spent.get("completion_tokens") or 0
            message = replayable(reply)
            messages.append(message)
            calls = message.get("tool_calls", [])
            if not calls:
                observation = env.invalid("Reply with a tool call.")
                messages.append({"role": "user", "content": observation.text})
            for call in calls:
                if not observation.done:
                    function = call["function"]
                    observation = act(env, function["name"], function["arguments"])
                    if function["name"] == "submit" and observation.result:
                        recipe = json.loads(function["arguments"])["recipe"]
                        recipe = json.loads(recipe) if isinstance(recipe, str) else recipe
                messages.append(
                    {"role": "tool", "tool_call_id": call["id"], "content": observation.text}
                )
    finally:
        usage["searches"] += env.searches
        env.close()
    return {
        "reward": observation.reward,
        "steps": env.steps,
        "recipe": recipe,
        "grade": observation.result,
        "transcript": transcript(messages),
    }


@dataclass(frozen=True)
class Budget:
    """Ceilings in USD over everything recorded in the episodes file."""

    model: float
    search: float
    sandbox: float

    def exhausted(self, episodes: list[dict]) -> str | None:
        spent = {
            "model": sum(e["usage"].get("usd_model", 0) for e in episodes),
            "search": sum(e["usage"].get("searches", 0) for e in episodes) * USD_PER_SEARCH,
            "sandbox": sum(e["seconds"] for e in episodes) * USD_PER_SANDBOX_SECOND,
        }
        for name, amount in spent.items():
            if amount >= getattr(self, name):
                return f"{name} budget of ${getattr(self, name):.2f} reached (${amount:.2f})"
        return None


def run_repairs(
    tasks: list[dict],
    arms: list[tuple[Model, str, bool]],
    episodes_path: Path,
    make_env: Callable[[bool], RepairEnv],
    budget: Budget,
    concurrency: int = 1,
    log: Callable[[str], None] = print,
) -> None:
    """Run every (model, name, with search) arm on every task, skipping finished episodes.

    Tasks are taken one after another across all arms, so a run that stops at a budget still
    compares the arms on the same tasks.
    """
    done = {
        (e["repo_url"], e["model"], e["search"])
        for e in records.read(episodes_path)
        if e["error"] is None
    }
    queue = [
        (task, *arm)
        for task in tasks
        for arm in arms
        if (task["repo_url"], arm[1], arm[2]) not in done
    ]

    def one(item: tuple) -> None:
        task, model, name, search = item
        stop = budget.exhausted(records.read(episodes_path))
        if stop:
            log(f"skipped {task['repo_url']}: {stop}")
            return
        record = {"repo_url": task["repo_url"], "model": name, "search": search}
        usage, started = Counter(), time.monotonic()
        try:
            record |= run_episode(make_env(search), model, task, usage) | {"error": None}
        except Exception as error:
            record |= {"reward": 0.0, "error": f"{type(error).__name__}: {error}"}
        record |= {"usage": dict(usage), "seconds": round(time.monotonic() - started, 1)}
        records.append(episodes_path, record)
        log(
            f"{name} search={search} {record['repo_url']}: "
            f"{record['error'] or record['reward']} steps={record.get('steps')} "
            f"${usage['usd_model']:.4f} {record['seconds']}s"
        )

    pool = ThreadPoolExecutor(max_workers=concurrency)
    try:
        list(pool.map(one, queue))
    except BaseException:
        pool.shutdown(wait=False, cancel_futures=True)
        sandbox.kill_all()
        raise
    pool.shutdown()
