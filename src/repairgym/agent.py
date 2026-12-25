"""Drive a repair episode with a chat model that calls tools."""

import json
import os
from collections.abc import Callable
from pathlib import Path

import httpx

from repairgym import records
from repairgym.env import REPAIRABLE, Observation, RepairEnv
from repairgym.http import request

ENDPOINT = "https://router.huggingface.co/v1/chat/completions"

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
SUBMIT = _tool("submit", "Submit your final install recipe for grading.", "recipe", "object")


class HuggingFaceModel:
    """Hugging Face Inference Providers through the OpenAI-compatible router."""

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
            json={"model": self.name, "messages": messages, "tools": tools},
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]


def act(env: RepairEnv, name: str, arguments: str) -> Observation:
    """Apply one tool call. Malformed calls still cost a step, so a confused model terminates."""
    actions = {
        "shell": (env.shell, "command", str),
        "search": (env.search, "query", str),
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


def run_episode(env: RepairEnv, model: Model, task: dict) -> dict:
    observation = env.reset(task)
    tools = [SHELL, *([SEARCH] if env.search_client else []), SUBMIT]
    messages = [{"role": "user", "content": observation.text}]
    try:
        while not observation.done:
            reply = model(messages, tools)
            messages.append(reply)
            calls = reply.get("tool_calls") or []
            if not calls:
                observation = env.invalid("Reply with a tool call.")
                messages.append({"role": "user", "content": observation.text})
            for call in calls:
                if not observation.done:
                    function = call["function"]
                    observation = act(env, function["name"], function["arguments"])
                messages.append(
                    {"role": "tool", "tool_call_id": call["id"], "content": observation.text}
                )
    finally:
        env.close()
    return {
        "reward": observation.reward,
        "steps": env.steps,
        "grade": observation.result,
        "messages": messages,
    }


def run_repairs(
    results: list[dict],
    episodes_path: Path,
    make_env: Callable[[], RepairEnv],
    model: Model,
    model_name: str,
    limit: int | None = None,
    log: Callable[[str], None] = print,
) -> None:
    """One episode per repairable repository; finished ones are skipped on the next run."""
    env = make_env()
    search = env.search_client is not None
    done = {
        (e["repo_url"], e["model"], e["search"])
        for e in records.read(episodes_path)
        if e["error"] is None
    }
    tasks = [
        r
        for r in results
        if r["outcome"] in REPAIRABLE and (r["repo_url"], model_name, search) not in done
    ]
    for task in tasks[:limit]:
        record = {"repo_url": task["repo_url"], "model": model_name, "search": search}
        try:
            record |= run_episode(make_env(), model, task) | {"error": None}
        except Exception as error:
            record |= {"reward": 0.0, "error": f"{type(error).__name__}: {error}"}
        records.append(episodes_path, record)
        log(f"{record['repo_url']}: {record['error'] or record['reward']}")
