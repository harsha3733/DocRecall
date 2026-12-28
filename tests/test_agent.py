import json

import httpx
import pytest
from groq import BadRequestError, RateLimitError

from docrecall.agent import BadToolCall, LimitReached, ask, call_groq
from docrecall.ingest import build_document
from docrecall.tools import WebResult

DOC = build_document("Topics", [("1", "Cats hunt mice."), ("2", "Volcanoes throw out lava."), ("3", "Bread needs yeast.")])
WEB = [WebResult("Docs", "https://example.com/a", "Actions run workflows."), WebResult("Blog", "https://example.com/b", "More.")]


def say(text):
    return {"role": "assistant", "content": text}


def use(tool, arguments):
    arguments = arguments if isinstance(arguments, str) else json.dumps(arguments)
    return {"role": "assistant", "content": None,
            "tool_calls": [{"id": "call", "type": "function", "function": {"name": tool, "arguments": arguments}}]}


class FakeModel:
    """Gives the scripted replies in order and remembers what it was sent."""

    def __init__(self, *replies):
        self.replies, self.sent, self.allowed = list(replies), [], []

    def __call__(self, messages, allow_tools, on_wait):
        self.sent.append(messages)
        self.allowed.append(allow_tools)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def run(model, question="question", history=(), web=lambda query: WEB):
    return ask(question, list(history), DOC, llm=model, web=web)


def test_direct_answer_uses_no_tool():
    answer = run(FakeModel(say("Hello!")))
    assert (answer.text, answer.tools, answer.sources) == ("Hello!", [], [])


def test_pdf_answer_lists_cited_passages_only():
    model = FakeModel(use("search_pdf", {"query": "lava"}), say("Lava comes out [1]."))
    answer = run(model)
    assert answer.tools == ["search_pdf"]
    assert [(s.number, s.kind, s.page) for s in answer.sources] == [(1, "pdf", "2")]
    assert "[1] page 2: Volcanoes throw out lava." in model.sent[1][-1]["content"]


def test_unknown_citation_removed():
    answer = run(FakeModel(use("search_pdf", {"query": "lava"}), say("Lava [1] and more [9].")))
    assert answer.text == "Lava [1] and more."


@pytest.mark.parametrize("cited", ["Lava 【1】.", "Lava 【1†L1-L3】.", "Lava [1, 9]."])
def test_other_citation_styles(cited):
    answer = run(FakeModel(use("search_pdf", {"query": "lava"}), say(cited)))
    assert answer.text == "Lava [1]."
    assert [s.number for s in answer.sources] == [1]


def test_brackets_in_code_are_left_alone():
    text = "Use `list[9]` [1].\n```\nx = [7]\n```"
    assert run(FakeModel(use("search_pdf", {"query": "lava"}), say(text))).text == text


def test_same_passage_found_twice_keeps_its_number():
    answer = run(FakeModel(use("search_pdf", {"query": "lava"}), use("search_pdf", {"query": "lava"}), say("Lava [1].")))
    assert [s.number for s in answer.sources] == [1]


def test_missing_in_pdf_uses_web():
    model = FakeModel(use("search_pdf", {"query": "actions"}), use("web_lookup", {"query": "actions"}), say("It runs workflows [4]."))
    answer = run(model)
    assert answer.tools == ["search_pdf", "web_lookup"]
    assert answer.text == "Not in this PDF. From the web:\n\nIt runs workflows [4]."
    assert [(s.number, s.kind, s.title, s.url) for s in answer.sources] == [(4, "web", "Docs", "https://example.com/a")]


def test_web_sources_listed_even_if_not_cited():
    answer = run(FakeModel(use("search_pdf", {"query": "actions"}), use("web_lookup", {"query": "actions"}), say("It runs workflows.")))
    assert answer.text.startswith("Not in this PDF. From the web:")
    assert [s.url for s in answer.sources] == ["https://example.com/a", "https://example.com/b"]


def test_answer_from_both_is_not_marked_as_missing():
    answer = run(FakeModel(use("search_pdf", {"query": "lava"}), use("web_lookup", {"query": "lava"}), say("Lava [1], news [4].")))
    assert answer.text == "Lava [1], news [4]."


def test_stops_after_three_tools():
    search = use("search_pdf", {"query": "lava"})
    model = FakeModel(search, search, search, say("Done."))
    assert run(model).text == "Done."
    assert model.allowed == [True, True, True, False]


@pytest.mark.parametrize("bad", [use("send_email", {"to": "x"}), use("search_pdf", "{broken"), use("search_pdf", {"q": "x"}),
                                 use("search_pdf", {"query": 5}), use("search_pdf", "[]"), use("calculator", {"expression": "1/0"})])
def test_bad_tool_call_is_reported_back(bad):
    model = FakeModel(bad, say("Sorry."))
    assert run(model).text == "Sorry."
    assert model.sent[1][-1]["role"] == "tool"
    assert model.sent[1][-1]["content"].startswith("Error:")


def test_tool_call_groq_rejects_is_tried_again():
    model = FakeModel(BadToolCall(), say("Fine now."))
    assert run(model).text == "Fine now."


def test_only_the_first_of_two_tool_calls_runs():
    two = use("calculator", {"expression": "1+1"})
    two["tool_calls"] = two["tool_calls"] * 2
    model = FakeModel(two, say("2"))
    assert run(model).tools == ["calculator"]
    assert len(model.sent[1][-2]["tool_calls"]) == 1


def test_web_failure():
    def broken(query):
        raise ConnectionError("no network")

    model = FakeModel(use("web_lookup", {"query": "news"}), say("The web search failed."))
    answer = run(model, web=broken)
    assert answer.sources == []
    assert "no network" not in model.sent[1][-1]["content"]


def test_history_sends_last_four_exchanges_in_order():
    model = FakeModel(say("ok"))
    run(model, question="now", history=[(f"q{n}", f"a{n}") for n in range(6)])
    sent = [m["content"] for m in model.sent[0] if m["role"] != "system"]
    assert sent == ["q2", "a2", "q3", "a3", "q4", "a4", "q5", "a5", "now"]


def test_old_citations_are_not_sent_again():
    model = FakeModel(say("ok"))
    run(model, history=[("q", "Use stash [2].")])
    assert model.sent[0][2]["content"] == "Use stash."


def test_lookalike_hyphens_and_spaces_become_real_ones():
    assert run(FakeModel(say("`git\u202fcommit\u00a0\u2011\u2011amend`"))).text == "`git commit --amend`"


def test_empty_reply_is_an_error():
    with pytest.raises(RuntimeError):
        run(FakeModel(say("")))


class FakeGroq:
    """Stands in for the Groq client: raises or returns each scripted item in turn."""

    def __init__(self, *items):
        self.items = list(items)
        self.chat = self.completions = self

    def create(self, **request):
        self.request = request
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def error(kind, status, headers=None, body=None):
    request = httpx.Request("POST", "https://api.groq.com")
    return kind("failed", response=httpx.Response(status, headers=headers, request=request), body=body)


def completion(text):
    from groq.types.chat import ChatCompletion

    return ChatCompletion.model_validate({"id": "1", "created": 1, "model": "m", "object": "chat.completion", "choices": [
        {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text, "reasoning": "hidden"}}]})


def test_short_limit_waits_and_tries_again():
    waits = []
    client = FakeGroq(error(RateLimitError, 429, {"retry-after": "5"}), completion("hi"))
    assert call_groq([], True, waits.append, client=client, sleep=waits.append) == say("hi")
    assert waits == [5, 5]


@pytest.mark.parametrize("headers, daily", [({"retry-after": "3000"}, True), ({}, False)])
def test_long_limit_stops(headers, daily):
    client = FakeGroq(*[error(RateLimitError, 429, headers)] * 3)
    with pytest.raises(LimitReached) as caught:
        call_groq([], True, lambda s: None, client=client, sleep=lambda s: None)
    assert caught.value.daily is daily


def test_groq_rejecting_a_tool_call():
    client = FakeGroq(error(BadRequestError, 400, body={"error": {"code": "tool_use_failed"}}))
    with pytest.raises(BadToolCall):
        call_groq([], True, lambda s: None, client=client)


def test_no_tools_are_offered_when_not_allowed():
    client = FakeGroq(completion("hi"))
    call_groq([], False, lambda s: None, client=client)
    assert "tools" not in client.request


def test_reports_each_step_as_it_happens():
    steps = []
    model = FakeModel(use("search_pdf", {"query": "lava"}), use("web_lookup", {"query": "volcano"}), say("Yes [4]."))
    ask("question", [], DOC, llm=model, web=lambda query: WEB, on_event=steps.append)
    assert steps[0] == {"type": "tool", "tool": "search_pdf", "argument": "lava"}
    assert steps[1]["type"] == "found" and sorted(steps[1]["places"]) == ["1", "2", "3"]
    assert steps[2:] == [
        {"type": "tool", "tool": "web_lookup", "argument": "volcano"},
        {"type": "found", "tool": "web_lookup", "places": ["example.com"]},
    ]


def test_reports_waiting_for_the_limit():
    steps = []

    def busy(messages, allow_tools, on_wait):
        on_wait(9)
        return say("Hello")

    ask("Hi", [], DOC, llm=busy, on_event=steps.append)
    assert steps == [{"type": "waiting", "seconds": 9}]
