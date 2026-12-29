import json

import anthropic
import httpx
import openai
import pytest
from anthropic.types import Message
from openai.types.chat import ChatCompletion

from docrecall import models
from docrecall.models import BadToolCall, LimitReached, call_claude, call_model, call_openai_style, provider

KEYS = ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "XAI_API_KEY", "GROQ_API_KEY"]
GROQ = models.PROVIDERS[-1]
CLAUDE = models.PROVIDERS[1]


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)


class FakeClient:
    """Stands in for a company's client: raises or returns each scripted item in turn."""

    def __init__(self, *items):
        self.items = list(items)
        self.chat = self.completions = self.messages = self

    def create(self, **request):
        self.request = request
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def error(kind, status, headers=None, body=None):
    request = httpx.Request("POST", "https://api.example.com")
    return kind("failed", response=httpx.Response(status, headers=headers, request=request), body=body)


def completion(text):
    return ChatCompletion.model_validate({"id": "1", "created": 1, "model": "m", "object": "chat.completion", "choices": [
        {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text, "reasoning": "hidden"}}]})


def claude_reply(*content, stop_reason="end_turn"):
    return Message.model_validate({"id": "1", "type": "message", "role": "assistant", "model": "m", "content": list(content),
                                   "stop_reason": stop_reason, "usage": {"input_tokens": 1, "output_tokens": 1}})


def ask_groq(client, allow_tools=True, on_wait=lambda s: None, sleep=lambda s: None):
    return call_openai_style(GROQ, [], allow_tools, on_wait, client=client, sleep=sleep)


@pytest.mark.parametrize("filled, chosen", [
    (KEYS, "OpenAI"), (KEYS[1:], "Claude"), (KEYS[2:], "Grok"), (KEYS[3:], "Groq"), (["OPENAI_API_KEY", "GROQ_API_KEY"], "OpenAI")])
def test_the_first_key_with_a_value_is_used(monkeypatch, filled, chosen):
    for key in KEYS:
        monkeypatch.setenv(key, "secret" if key in filled else "  ")
    assert provider().name == chosen


def test_no_key_at_all_names_the_choices():
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY, ANTHROPIC_API_KEY, XAI_API_KEY, GROQ_API_KEY"):
        provider()


@pytest.mark.parametrize("key, function", [("ANTHROPIC_API_KEY", "call_claude"), ("XAI_API_KEY", "call_openai_style")])
def test_the_chosen_company_is_called(monkeypatch, key, function):
    monkeypatch.setenv(key, "secret")
    monkeypatch.setattr(models, function, lambda chosen, *rest: chosen.key)
    assert call_model([], True, lambda s: None) == key


def test_short_limit_waits_and_tries_again():
    waits = []
    client = FakeClient(error(openai.RateLimitError, 429, {"retry-after": "5"}), completion("hi"))
    assert ask_groq(client, on_wait=waits.append, sleep=waits.append) == {"role": "assistant", "content": "hi"}
    assert waits == [5, 5]


@pytest.mark.parametrize("headers, body, daily", [
    ({"retry-after": "3000"}, None, True), ({}, None, False), ({}, {"code": "insufficient_quota"}, True)])
def test_long_limit_stops(headers, body, daily):
    with pytest.raises(LimitReached) as caught:
        ask_groq(FakeClient(*[error(openai.RateLimitError, 429, headers, body)] * 3))
    assert caught.value.daily is daily


def test_a_rejected_tool_call():
    with pytest.raises(BadToolCall):
        ask_groq(FakeClient(error(openai.BadRequestError, 400, body={"code": "tool_use_failed"})))


def test_no_tools_are_offered_when_not_allowed():
    client = FakeClient(completion("hi"))
    ask_groq(client, allow_tools=False)
    assert "tools" not in client.request


THINKING = {"type": "thinking", "thinking": "", "signature": "s"}
SEARCH = {"type": "tool_use", "id": "t1", "name": "search_pdf", "input": {"query": "lava"}}
QUESTION = [{"role": "system", "content": "Rules"}, {"role": "user", "content": "What is lava?"}]


def test_claude_uses_a_tool_then_answers():
    client = FakeClient(claude_reply(THINKING, SEARCH, stop_reason="tool_use"), claude_reply({"type": "text", "text": "Rock [1]."}))
    call = call_claude(CLAUDE, QUESTION, True, lambda s: None, client=client)
    assert client.request["system"] == "Rules"
    assert client.request["messages"] == QUESTION[1:]
    assert client.request["tools"][0]["input_schema"]["required"] == ["query"]
    [tool_call] = call["tool_calls"]
    assert tool_call["id"] == "t1"
    assert json.loads(tool_call["function"]["arguments"]) == {"query": "lava"}

    result = {"role": "tool", "tool_call_id": "t1", "content": "[1] page 2: rock"}
    answer = call_claude(CLAUDE, [*QUESTION, call, result], False, lambda s: None, client=client)
    assert (answer["content"], "tool_calls" in answer) == ("Rock [1].", False)
    _, thought, found = client.request["messages"]
    assert [block.type for block in thought["content"]] == ["thinking", "tool_use"]  # Claude needs its own words back unchanged
    assert found == {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "[1] page 2: rock"}]}
    assert client.request["tool_choice"] == {"type": "none"}


def test_claude_declining_is_said_plainly():
    client = FakeClient(claude_reply(stop_reason="refusal"))
    assert "can't help" in call_claude(CLAUDE, QUESTION, True, lambda s: None, client=client)["content"]


def test_claude_limits_are_waited_out_too():
    waits = []
    client = FakeClient(error(anthropic.RateLimitError, 429, {"retry-after": "3"}), claude_reply({"type": "text", "text": "Hi"}))
    assert call_claude(CLAUDE, QUESTION, True, waits.append, client=client, sleep=waits.append)["content"] == "Hi"
    assert waits == [3, 3]
