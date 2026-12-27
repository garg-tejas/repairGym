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

from repairgym import check, records, sandbox
from repairgym.env import COMMAND_TIMEOUT, TRY_TIMEOUT, Observation, RepairEnv
from repairgym.web import request

ENDPOINT = "https://router.huggingface.co/v1/chat/completions"
MAX_REPLY_TOKENS = 8192
# Asked of every model; one that does not reason ignores it.
REASONING_EFFORT = "medium"
REQUEST_TIMEOUT = 600
OPENAI_ENDPOINT = "https://api.openai.com/v1/responses"
ANTHROPIC_ENDPOINT = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
# USD per million tokens: uncached input, cached input, cache writes, output. From the providers'
# pricing pages on 26 December 2026.
OPENAI_PRICES = {"gpt-6-luna": (0.10, 0.01, 0.125, 0.50)}
# Haiku 5.5 costs five times as much for a prompt over 100,000 tokens.
ANTHROPIC_PRICES = {"claude-haiku-5-5": (0.10, 0.01, 0.125, 0.50)}
LONG_PROMPT_TOKENS, LONG_PROMPT_FACTOR = 100_000, 5
# What a transcript keeps of each message; full tool output is rarely needed afterwards.
KEPT_CHARS = 1200
# List prices, used to stop a run before it exceeds its budget.
USD_PER_SEARCH = 0.007
USD_PER_SANDBOX_SECOND = 2 * 0.000014 + 4 * 0.0000045

# Takes the conversation and tool definitions, returns an OpenAI-style assistant message.
Model = Callable[[list[dict], list[dict]], dict]


def _tool(name: str, description: str, argument: str, schema: dict) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {argument: schema},
                "required": [argument],
            },
        },
    }


def _strings(description: str) -> dict:
    return {"type": "array", "items": {"type": "string"}, "description": description}


TEXT = {"type": "string"}
RECIPE = {
    "type": "object",
    "properties": {
        "python": {"type": "string", "description": 'Python version as a string, such as "3.10"'},
        "apt": _strings("Debian package names"),
        "pre_install": _strings('Requirements installed first, each such as "name" or "name<2"'),
        "extra": _strings("Additional requirements"),
        "overrides": _strings('Requirements replacing the repository\'s pins, such as "name==1.0"'),
        "build_constraints": _strings("Version limits for packages used to build other packages"),
        "no_build_isolation": {"type": "boolean"},
    },
    "additionalProperties": False,
}

SHELL = _tool(
    "shell",
    "Run a shell command in your sandbox. Each command runs in a new shell and is stopped after "
    f"{COMMAND_TIMEOUT} seconds. Of a long output only the start and the end are returned.",
    "command",
    TEXT,
)
SEARCH = _tool("search", "Search the web.", "query", TEXT)
TRY = _tool(
    "try_recipe",
    f"Run the check on a recipe in your sandbox. It is stopped after {TRY_TIMEOUT} seconds.",
    "recipe",
    RECIPE,
)
SUBMIT = _tool("submit", "Submit your final install recipe for grading.", "recipe", RECIPE)


class OutOfCredit(RuntimeError):
    """The model account cannot pay for more requests, so trying further episodes is pointless."""


class HuggingFaceModel:
    """Hugging Face Inference Providers through the OpenAI-compatible router.

    The name may end in ":provider" to pin who serves the model.
    """

    def __init__(self, name: str, client: httpx.Client | None = None, token: str | None = None):
        self.name = name
        self.token = token or os.environ["HF_TOKEN"]
        self.client = client or httpx.Client(timeout=REQUEST_TIMEOUT)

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
                "reasoning_effort": REASONING_EFFORT,
                "temperature": 1,
            },
        )
        if response.status_code == 402:
            raise OutOfCredit(response.text[:300])
        if response.is_error:
            raise RuntimeError(
                f"model request failed: {response.status_code} {response.text[:300]}"
            )
        body = response.json()
        choice = body["choices"][0]
        raw = {"message": choice["message"], "finish_reason": choice.get("finish_reason")}
        usage = body.get("usage") or {}
        reply = choice["message"] | {"usage": usage, "raw": raw | {"usage": usage}}
        return reply | ({"truncated": True} if choice.get("finish_reason") == "length" else {})


class OpenAIModel:
    """OpenAI's Responses API, with the model's default reasoning effort.

    Chat Completions takes tools from this family only with reasoning switched off. Reasoning
    items are sent back encrypted, so nothing is stored on OpenAI's side between steps.
    """

    def __init__(self, name: str, client: httpx.Client | None = None, key: str | None = None):
        self.name = name
        self.prices = OPENAI_PRICES[name]
        self.key = key or os.environ["OPENAI_API_KEY"]
        self.client = client or httpx.Client(timeout=REQUEST_TIMEOUT)

    def __call__(self, messages: list[dict], tools: list[dict]) -> dict:
        items = []
        for message in messages:
            if "output_items" in message:
                items += message["output_items"]
            elif message["role"] == "tool":
                output = {"call_id": message["tool_call_id"], "output": message["content"]}
                items.append({"type": "function_call_output"} | output)
            else:
                items.append({"role": message["role"], "content": message["content"]})
        response = request(
            self.client,
            "POST",
            OPENAI_ENDPOINT,
            headers={"Authorization": f"Bearer {self.key}"},
            json={
                "model": self.name,
                "input": items,
                "tools": [
                    {"type": "function", "strict": False} | tool["function"] for tool in tools
                ],
                "max_output_tokens": MAX_REPLY_TOKENS,
                "reasoning": {"effort": REASONING_EFFORT},
                "store": False,
                "include": ["reasoning.encrypted_content"],
            },
        )
        if response.status_code == 402 or "insufficient_quota" in response.text[:1000]:
            raise OutOfCredit(response.text[:300])
        if response.is_error:
            raise RuntimeError(
                f"model request failed: {response.status_code} {response.text[:300]}"
            )
        body = response.json()
        output, text, calls = body["output"], "", []
        for item in output:
            if item["type"] == "message":
                text += "".join(part.get("text", "") for part in item["content"])
            elif item["type"] == "function_call":
                function = {"name": item["name"], "arguments": item["arguments"]}
                calls.append({"id": item["call_id"], "function": function})
        # A reply cut off by the token limit can hold reasoning with nothing after it, which
        # the API refuses to take back.
        if output and output[-1]["type"] == "reasoning":
            output = [item for item in output if item["type"] != "reasoning"]
        usage = body.get("usage") or {}
        details = usage.get("input_tokens_details") or {}
        cached = details.get("cached_tokens") or 0
        written = details.get("cache_write_tokens") or 0
        uncached = (usage.get("input_tokens") or 0) - cached - written
        tokens = (uncached, cached, written, usage.get("output_tokens") or 0)
        spent = {
            "cost": token_cost(tokens, self.prices),
            "prompt_tokens": usage.get("input_tokens"),
            "completion_tokens": usage.get("output_tokens"),
        }
        status = body.get("status")
        reason = (body.get("incomplete_details") or {}).get("reason") or status
        raw = {"output": body["output"], "finish_reason": reason, "usage": usage}
        reply = {"content": text, "tool_calls": calls, "output_items": output}
        cut = {"truncated": True} if reason == "max_output_tokens" else {}
        return reply | {"usage": spent, "raw": raw} | cut


def replayable(reply: dict) -> dict:
    """The parts of a reply that go back to the model. Unparseable arguments would be refused."""
    message = {"role": "assistant", "content": reply.get("content") or ""}
    if reply.get("output_items"):
        message["output_items"] = [_sendable(item) for item in reply["output_items"]]
    if reply.get("reasoning_details"):
        message["reasoning_details"] = reply["reasoning_details"]
    calls = []
    for call in reply.get("tool_calls") or []:
        arguments = _parseable(call["function"]["arguments"])
        function = {"name": call["function"]["name"], "arguments": arguments}
        calls.append({"id": call["id"], "type": "function", "function": function})
    if calls:
        message["tool_calls"] = calls
    return message


def token_cost(tokens: tuple, prices: tuple) -> float:
    return sum(n * price for n, price in zip(tokens, prices, strict=True)) / 1e6


class AnthropicModel:
    """Anthropic's Messages API, with the model's default thinking and effort.

    The reply's content blocks are sent back unchanged, as thinking with tools requires. Prompt
    caching is switched on, which changes the price of a request and not the answer.
    """

    def __init__(self, name: str, client: httpx.Client | None = None, key: str | None = None):
        self.name = name
        self.prices = ANTHROPIC_PRICES[name]
        self.key = key or os.environ["ANTHROPIC_API_KEY"]
        self.client = client or httpx.Client(timeout=REQUEST_TIMEOUT)

    def __call__(self, messages: list[dict], tools: list[dict]) -> dict:
        turns = []
        for message in messages:
            if message["role"] == "tool":
                result = {
                    "type": "tool_result",
                    "tool_use_id": message["tool_call_id"],
                    "content": message["content"],
                }
                # All the results of one reply go in a single user turn.
                if turns[-1]["role"] == "user" and isinstance(turns[-1]["content"], list):
                    turns[-1]["content"].append(result)
                else:
                    turns.append({"role": "user", "content": [result]})
            elif message["role"] == "user":
                turns.append({"role": "user", "content": message["content"]})
            elif message.get("output_items"):
                turns.append({"role": "assistant", "content": message["output_items"]})
        response = request(
            self.client,
            "POST",
            ANTHROPIC_ENDPOINT,
            headers={"x-api-key": self.key, "anthropic-version": ANTHROPIC_VERSION},
            json={
                "model": self.name,
                "messages": turns,
                "tools": [
                    {
                        "name": tool["function"]["name"],
                        "description": tool["function"]["description"],
                        "input_schema": tool["function"]["parameters"],
                    }
                    for tool in tools
                ],
                "max_tokens": MAX_REPLY_TOKENS,
                "thinking": {"type": "adaptive"},
                "output_config": {"effort": REASONING_EFFORT},
                "cache_control": {"type": "ephemeral"},
            },
        )
        if response.status_code == 402 or "credit balance is too low" in response.text[:1000]:
            raise OutOfCredit(response.text[:300])
        if response.is_error:
            raise RuntimeError(
                f"model request failed: {response.status_code} {response.text[:300]}"
            )
        body = response.json()
        content, text, calls = body["content"], "", []
        for block in content:
            if block["type"] == "text":
                text += block["text"]
            elif block["type"] == "tool_use":
                function = {"name": block["name"], "arguments": json.dumps(block["input"])}
                calls.append({"id": block["id"], "function": function})
        # A reply cut off before any text or tool call is not sent back.
        if all("thinking" in block["type"] for block in content):
            content = []
        usage = body.get("usage") or {}
        tokens = tuple(
            usage.get(key) or 0
            for key in (
                "input_tokens",
                "cache_read_input_tokens",
                "cache_creation_input_tokens",
                "output_tokens",
            )
        )
        prompt = sum(tokens[:3])
        factor = LONG_PROMPT_FACTOR if prompt > LONG_PROMPT_TOKENS else 1
        spent = {
            "cost": token_cost(tokens, self.prices) * factor,
            "prompt_tokens": prompt,
            "completion_tokens": tokens[3],
        }
        raw = {"content": body["content"], "finish_reason": body.get("stop_reason"), "usage": usage}
        reply = {"content": text, "tool_calls": calls, "output_items": content}
        cut = {"truncated": True} if body.get("stop_reason") == "max_tokens" else {}
        return reply | {"usage": spent, "raw": raw} | cut


def _parseable(arguments: str) -> str:
    try:
        json.loads(arguments)
    except (TypeError, json.JSONDecodeError):
        return "{}"
    return arguments


def _sendable(item: dict) -> dict:
    """An item of a reply as it goes back to the API that sent it."""
    if item["type"] != "function_call":
        return item
    return item | {"arguments": _parseable(item["arguments"])}


# Repositories under repair carry their authors' addresses; records that get published should not.
EMAIL = re.compile(r"(?<![\w.+-])(?!git@)[\w.+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}(?![\w-])")


def redacted(text: str) -> str:
    return EMAIL.sub("<email>", text)


def redacted_all(value):
    """redacted, over every string in a JSON value."""
    if isinstance(value, dict):
        return {key: redacted_all(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redacted_all(item) for item in value]
    return redacted(value) if isinstance(value, str) else value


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


def arguments_json(text: str):
    """JSON from a model. A decimal stays as written: a Python of 3.10 must not become 3.1."""
    return json.loads(text, parse_float=str)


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
        value = arguments_json(arguments)[key]
        if kind is dict and isinstance(value, str):
            value = arguments_json(value)
        if not isinstance(value, kind):
            raise TypeError(f"{key} must be of type {kind.__name__}")
    except (KeyError, TypeError, json.JSONDecodeError) as error:
        return env.invalid(f"Invalid tool call: {error!r}")
    return method(value)


def plain_text_recipe(text: str) -> dict | None:
    """The last recipe written out as JSON in a reply, bare or under "recipe" or "submit"."""
    decoder, found, start = json.JSONDecoder(parse_float=str), None, text.find("{")
    while start >= 0:
        try:
            value, end = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            start = text.find("{", start + 1)
            continue
        start = text.find("{", end)
        wrapped = False
        for key in ("submit", "recipe"):
            if isinstance(value.get(key), dict):
                value, wrapped = value[key], True
        try:
            # An empty object is a recipe only where it is called one.
            if wrapped or value:
                found = check.validate_recipe(value)
        except ValueError:
            pass
    return found


def run_episode(
    env: RepairEnv, model: Model, task: dict, usage: Counter, replies: list | None = None
) -> dict:
    """Play one episode. Spending is added to usage as it happens, so a crash still counts it.

    Each reply is added to replies as the API sent it. If the steps run out with nothing
    submitted and the model's last reply was a recipe in plain text, that recipe is graded.
    """
    observation = env.reset(task)
    tools = [SHELL, *([SEARCH] if env.search_client else []), TRY, SUBMIT]
    messages = [{"role": "user", "content": observation.text}]
    recipe, written = None, None
    replies = [] if replies is None else replies
    try:
        while not observation.done:
            reply = model(messages, tools)
            spent = reply.pop("usage", {})
            replies.append(reply.pop("raw", None) or reply | {"usage": spent})
            usage["model_calls"] += 1
            usage["usd_model"] += spent.get("cost") or 0
            usage["prompt_tokens"] += spent.get("prompt_tokens") or 0
            usage["completion_tokens"] += spent.get("completion_tokens") or 0
            message = replayable(reply)
            messages.append(message)
            calls = message.get("tool_calls", [])
            written = None if calls else plain_text_recipe(message["content"])
            if not calls:
                cut = (
                    "Your reply was cut off at the output limit. " if reply.get("truncated") else ""
                )
                observation = env.invalid(f"{cut}Reply with a tool call.")
                messages.append({"role": "user", "content": observation.text})
            for call in calls:
                if not observation.done:
                    function = call["function"]
                    observation = act(env, function["name"], function["arguments"])
                    if function["name"] == "submit" and observation.result:
                        recipe = arguments_json(function["arguments"])["recipe"]
                        recipe = arguments_json(recipe) if isinstance(recipe, str) else recipe
                messages.append(
                    {"role": "tool", "tool_call_id": call["id"], "content": observation.text}
                )
        from_text = observation.result is None and written is not None
        if from_text:
            recipe, observation = written, env.grade(written)
    finally:
        usage["searches"] += env.searches
        env.close()
    return ({"from_text": True} if from_text else {}) | {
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
    run: int | None = None,
) -> None:
    """Run every (model, name, with search) arm on every task, skipping finished episodes.

    Tasks are taken one after another across all arms, so a run that stops at a budget still
    compares the arms on the same tasks. A run number tells repeats of the same arm apart.
    """
    done = {
        (e["repo_url"], e["model"], e["search"])
        for e in records.read(episodes_path)
        if e["error"] is None and e.get("run") == run
    }
    queue = [
        (task, *arm)
        for task in tasks
        for arm in arms
        if (task["repo_url"], arm[1], arm[2]) not in done
    ]

    no_credit = []

    def one(item: tuple) -> None:
        task, model, name, search = item
        stop = no_credit[0] if no_credit else budget.exhausted(records.read(episodes_path))
        if stop:
            log(f"skipped {task['repo_url']}: {stop}")
            return
        record = {"repo_url": task["repo_url"], "model": name, "search": search}
        if run is not None:
            record["run"] = run
        usage, started, replies = Counter(), time.monotonic(), []
        try:
            record |= run_episode(make_env(search), model, task, usage, replies) | {"error": None}
        except Exception as error:
            record |= {"reward": 0.0, "error": f"{type(error).__name__}: {error}"}
            if isinstance(error, OutOfCredit):
                no_credit.append("the model account is out of credit")
        record |= {"usage": dict(usage), "seconds": round(time.monotonic() - started, 1)}
        records.append(episodes_path, record)
        key = {k: record.get(k) for k in ("repo_url", "model", "search", "run", "error")}
        raw = key | {"replies": redacted_all(replies)}
        records.append(episodes_path.with_name("raw.jsonl"), raw)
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
