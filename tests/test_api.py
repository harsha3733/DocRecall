import json

import pytest
from fastapi.testclient import TestClient

from docrecall import api, storage
from docrecall.agent import Answer, Source
from docrecall.models import LimitReached
from tests.test_ingest import SENTENCE, make_pdf

client = TestClient(api.app)
PAGE = "http://localhost:5173"


@pytest.fixture(autouse=True)
def no_uploads():
    api.uploads.clear()


@pytest.fixture
def fake_ask(monkeypatch):
    """Replaces the agent. Set .result to an Answer or an exception, then read .calls."""

    class Fake:
        result = Answer("Use `git remote rename` [1].", ["search_pdf"], [Source(1, "pdf", "passage", page="55")])
        calls = []

        def __call__(self, question, history, doc, on_event):
            self.calls.append((question, history, doc))
            on_event({"type": "waiting", "seconds": 7})
            if isinstance(self.result, Exception):
                raise self.result
            return self.result

    fake = Fake()
    fake.calls = []
    monkeypatch.setattr(api, "ask", fake)
    return fake


def events(response):
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines()]


def post_question(question="How?", history=(), document_id=None):
    return client.post("/ask", json={"question": question, "history": list(history), "document_id": document_id})


def exchanges(count):
    return [{"question": f"q{n}", "answer": f"a{n}"} for n in range(count)]


def test_health():
    assert client.get("/health").json() == {"status": "ok", "max_pages": 100}


def test_answer_comes_with_its_sources(fake_ask):
    waiting, answer = events(post_question(" How? ", exchanges(1)))
    assert waiting == {"type": "waiting", "seconds": 7}
    assert answer["type"] == "answer"
    assert answer["text"] == "Use `git remote rename` [1]."
    assert answer["tools"] == ["search_pdf"]
    assert answer["sources"] == [{"number": 1, "kind": "pdf", "text": "passage", "page": "55", "title": "", "url": ""}]
    assert fake_ask.calls == [("How?", [("q0", "a0")], api.BOOK)]


def test_the_tenth_question_is_answered_and_the_eleventh_refused(fake_ask):
    assert events(post_question(history=exchanges(9)))[-1]["type"] == "answer"
    refused = post_question(history=exchanges(10))
    assert refused.status_code == 429
    assert "10 questions" in refused.json()["detail"]
    assert len(fake_ask.calls) == 1


def test_long_earlier_answers_are_shortened(fake_ask):
    events(post_question(history=[{"question": "q" * 9000, "answer": "a" * 9000}]))
    [(question, answer)] = fake_ask.calls[0][1]
    assert (len(question), len(answer)) == (500, 2000)


@pytest.mark.parametrize("question", ["", "   ", "x" * 501])
def test_empty_or_very_long_question_is_refused(fake_ask, question):
    assert post_question(question).status_code == 422
    assert fake_ask.calls == []


@pytest.mark.parametrize("seconds, daily, words", [(45, False, "45 seconds"), (4000, True, "Today's free limit")])
def test_limits_are_explained(fake_ask, seconds, daily, words):
    fake_ask.result = LimitReached(seconds)
    last = events(post_question())[-1]
    assert (last["type"], last["daily"]) == ("limit", daily)
    assert words in last["message"]


def test_other_failures_give_a_plain_message(fake_ask):
    fake_ask.result = RuntimeError("secret detail")
    last = events(post_question())[-1]
    assert last["type"] == "error"
    assert "secret" not in last["message"]


def test_an_uploaded_pdf_can_be_asked_about(fake_ask):
    *reading, ready = events(client.post("/documents", content=make_pdf([SENTENCE, SENTENCE])))
    assert reading == [{"type": "reading", "done": 2, "total": 2}]
    assert (ready["type"], ready["pages"]) == ("ready", 2)
    events(post_question(document_id=ready["document_id"]))
    assert "ordinary words" in fake_ask.calls[0][2].chunks[0].text


def test_a_bad_pdf_is_explained():
    [event] = events(client.post("/documents", content=b"not a pdf"))
    assert event == {"type": "error", "message": "This file could not be read as a PDF."}


def test_a_file_that_is_too_big_is_refused():
    response = client.post("/documents", content=b"0" * (10 * 1024 * 1024 + 1))
    assert response.status_code == 413
    assert "10 MB" in response.json()["detail"]


def test_a_forgotten_upload_is_explained(fake_ask):
    response = post_question(document_id="gone")
    assert response.status_code == 404
    assert "upload it again" in response.json()["detail"]


def test_only_the_newest_uploads_are_kept():
    ids = [events(client.post("/documents", content=make_pdf([SENTENCE])))[-1]["document_id"] for _ in range(11)]
    assert list(api.uploads) == ids[1:]


def test_one_upload_is_read_at_a_time():
    with api.reading:
        assert client.post("/documents", content=make_pdf([SENTENCE])).status_code == 503
    # Both a good and a bad file must free the place for the next one
    client.post("/documents", content=b"not a pdf")
    assert events(client.post("/documents", content=make_pdf([SENTENCE])))[-1]["type"] == "ready"


@pytest.mark.parametrize("origin, allowed", [(PAGE, PAGE), ("https://elsewhere.example", None)])
def test_browsers_accept_only_our_page(origin, allowed):
    response = client.get("/health", headers={"Origin": origin})
    assert response.headers.get("access-control-allow-origin") == allowed


CHAT_ID = {"Chat-Id": "00000000-0000-4000-8000-000000000001"}
SAVED = {"question": "How?", "answer": {"text": "Like this.", "tools": [], "sources": []}, "saved": False}


@pytest.fixture
def kept(monkeypatch):
    """Replaces the database with two dictionaries."""
    chats, documents = {}, {}
    monkeypatch.setattr(storage, "enabled", lambda: True)
    monkeypatch.setattr(storage, "save_chat", lambda chat_id, exchanges, document_id: chats.update({chat_id: exchanges}))
    monkeypatch.setattr(storage, "load_chat", chats.get)
    monkeypatch.setattr(storage, "save_document", lambda document_id, doc: documents.update({document_id: doc}))
    monkeypatch.setattr(storage, "load_document", documents.get)


def test_a_saved_chat_can_be_opened_again(kept):
    assert client.get("/chat", headers=CHAT_ID).json() == {"exchanges": None}
    assert client.put("/chat", headers=CHAT_ID, json={"exchanges": [SAVED]}).status_code == 204
    assert client.get("/chat", headers=CHAT_ID).json() == {"exchanges": [SAVED]}


@pytest.mark.parametrize("chat, status", [([SAVED] * 11, 422), ([{**SAVED, "question": "x" * 300_000}], 413)])
def test_a_chat_that_is_too_long_is_not_kept(kept, chat, status):
    assert client.put("/chat", headers=CHAT_ID, json={"exchanges": chat}).status_code == status


def test_without_a_database_a_chat_is_not_reported_as_saved():
    assert client.put("/chat", headers=CHAT_ID, json={"exchanges": [SAVED]}).status_code == 503


def test_an_easily_guessed_chat_id_is_refused(kept):
    assert client.get("/chat", headers={"Chat-Id": "1"}).status_code == 422


def test_an_uploaded_pdf_survives_a_restart(fake_ask, kept):
    document_id = events(client.post("/documents", content=make_pdf([SENTENCE])))[-1]["document_id"]
    api.uploads.clear()
    assert events(post_question(document_id=document_id))[-1]["type"] == "answer"
    assert "ordinary words" in fake_ask.calls[0][2].chunks[0].text


def test_an_upload_works_while_the_database_is_down(fake_ask, monkeypatch):
    def broken(document_id, doc):
        raise ConnectionError("secret address")

    monkeypatch.setattr(storage, "save_document", broken)
    ready = events(client.post("/documents", content=make_pdf([SENTENCE])))[-1]
    assert events(post_question(document_id=ready["document_id"]))[-1]["type"] == "answer"
