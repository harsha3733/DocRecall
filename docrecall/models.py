"""Asks an AI model for the agent's next step. The first company in PROVIDERS whose key has a value is used.

OpenAI, Grok and Groq understand the same requests. Claude has its own, so call_claude translates.
"""

import json
import math
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import openai

from docrecall.tools import TOOLS

if TYPE_CHECKING:
    import anthropic

MAX_WAIT_SECONDS = 60
A_DAY = 86_400


@dataclass(frozen=True)
class Provider:
    name: str
    key: str  # the setting that holds its API key
    model: str
    url: str | None = None  # None means the address its library already knows
    options: dict = field(default_factory=dict)


# Tried from top to bottom. To prefer another company, move its line up.
PROVIDERS = [
    # OpenAI allows tools with this kind of request only when reasoning is off
    Provider("OpenAI", "OPENAI_API_KEY", "gpt-6-luna", options={"reasoning_effort": "none"}),
    Provider("Claude", "ANTHROPIC_API_KEY", "claude-opus-5-6"),
    Provider("Grok", "XAI_API_KEY", "grok-4.7", "https://api.grok.com/v1"),
    Provider("Groq", "GROQ_API_KEY", "openai/gpt-oss-120b", "https://api.groq.com/openai/v1", {"temperature": 0}),
]


def provider() -> Provider:
    for candidate in PROVIDERS:
        if os.environ.get(candidate.key, "").strip():
            return candidate
    raise RuntimeError(f"No AI key found. Give one of these a value: {', '.join(p.key for p in PROVIDERS)}")


class LimitReached(Exception):
    """The company's limit is used up. A wait longer than a minute means the daily limit, or no credit left."""

    def __init__(self, seconds: int):
        super().__init__(f"The AI model's limit is reached, try again in {seconds} seconds")
        self.seconds = seconds
        self.daily = seconds > MAX_WAIT_SECONDS


class BadToolCall(Exception):
    """The company refused a tool call the model wrote, because it did not match the tool's description."""


def wait_out_limits(send: Callable, busy: type[Exception], on_wait: Callable[[int], None], sleep: Callable[[int], None]):
    """Calls send until it works. Waits out short limits, up to a minute in all. Busy is the error that reports a limit."""
    waited = 0
    while True:
        try:
            return send()
        except busy as error:
            seconds = math.ceil(float(error.response.headers.get("retry-after", MAX_WAIT_SECONDS)))
            if "insufficient_quota" in str(error.body):
                seconds = A_DAY
            if waited + seconds > MAX_WAIT_SECONDS:
                raise LimitReached(seconds) from error
            on_wait(seconds)
            sleep(seconds)
            waited += seconds


def call_openai_style(
    chosen: Provider,
    messages: list[dict],
    allow_tools: bool,
    on_wait: Callable[[int], None],
    client: openai.OpenAI | None = None,
    sleep: Callable[[int], None] = time.sleep,
) -> dict:
    client = client or openai.OpenAI(api_key=os.environ[chosen.key].strip(), base_url=chosen.url, max_retries=0, timeout=60)
    request = {"model": chosen.model, "messages": messages, **chosen.options}
    if allow_tools:
        request["tools"] = TOOLS
    try:
        reply = wait_out_limits(lambda: client.chat.completions.create(**request), openai.RateLimitError, on_wait, sleep)
    except openai.BadRequestError as error:
        if "tool_use_failed" in str(error.body):
            raise BadToolCall from error
        raise
    # Only these parts may be sent back in the next request
    return reply.choices[0].message.model_dump(include={"role", "content", "tool_calls"}, exclude_none=True)


CLAUDE_TOOLS = [
    {"name": f["name"], "description": f["description"], "input_schema": f["parameters"]} for f in (t["function"] for t in TOOLS)
]


def for_claude(message: dict) -> dict:
    if message["role"] == "tool":
        result = {"type": "tool_result", "tool_use_id": message["tool_call_id"], "content": message["content"]}
        return {"role": "user", "content": [result]}
    # Claude needs its own earlier reply back unchanged, thoughts included
    return {"role": message["role"], "content": message.get("claude_content", message["content"])}


def call_claude(
    chosen: Provider,
    messages: list[dict],
    allow_tools: bool,
    on_wait: Callable[[int], None],
    client: "anthropic.Anthropic | None" = None,
    sleep: Callable[[int], None] = time.sleep,
) -> dict:
    import anthropic  # here, because loading it slows the start of a small server

    client = client or anthropic.Anthropic(api_key=os.environ[chosen.key].strip(), max_retries=0, timeout=60)
    instructions, *chat = messages
    request = {
        "model": chosen.model,
        "max_tokens": 16_000,
        "system": instructions["content"],
        "messages": [for_claude(message) for message in chat],
        "tools": CLAUDE_TOOLS,
        "tool_choice": {"type": "auto", "disable_parallel_tool_use": True} if allow_tools else {"type": "none"},
        "output_config": {"effort": "low"},  # short answers from given passages need little thought
    }
    reply = wait_out_limits(lambda: client.messages.create(**request), anthropic.RateLimitError, on_wait, sleep)
    if reply.stop_reason == "refusal":
        return {"role": "assistant", "content": "The AI model can't help with that question."}
    text = "".join(block.text for block in reply.content if block.type == "text")
    message = {"role": "assistant", "content": text, "claude_content": reply.content}
    calls = [
        {"id": block.id, "type": "function", "function": {"name": block.name, "arguments": json.dumps(block.input)}}
        for block in reply.content
        if block.type == "tool_use"
    ]
    return {**message, "tool_calls": calls} if calls else message


def call_model(messages: list[dict], allow_tools: bool, on_wait: Callable[[int], None]) -> dict:
    """Asks the model for its next step: a tool to use, or the answer."""
    chosen = provider()
    call = call_claude if chosen.name == "Claude" else call_openai_style
    return call(chosen, messages, allow_tools, on_wait)
