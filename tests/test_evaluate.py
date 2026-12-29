import json

import pytest

from docrecall.agent import NOT_IN_PDF, Answer, Source
from docrecall.ingest import build_document
from evaluation.evaluate import QUESTIONS, has_facts, right_tools, run_questions, search_score


def test_search_score():
    doc = build_document("Topics", [(str(n), text) for n, text in enumerate(
        ["Cats hunt mice.", "Volcanoes throw out lava.", "Invoices list money owed.",
         "Bread needs yeast.", "Trains run on rails.", "Violins have four strings.",
         "Penguins cannot fly.", "Chess has two queens.", "Rice grows in water.", "Glass is made from sand."], start=1)])
    questions = [
        {"id": "q1", "kind": "book", "question": "What do volcanoes throw out?", "pages": ["2"]},
        {"id": "q2", "kind": "book", "question": "What do volcanoes throw out?", "pages": ["99"]},
        {"id": "q3", "kind": "web", "question": "What is the news?", "pages": []},
    ]
    assert search_score(doc, questions) == (1, ["q2"])


def test_question_set_matches_the_design():
    kinds = [q["kind"] for q in QUESTIONS]
    assert {k: kinds.count(k) for k in kinds} == {"book": 20, "check": 10, "missing": 4, "calculator": 3, "web": 3}
    assert len({q["id"] for q in QUESTIONS}) == 40
    assert all(q["pages"] and q["facts"] for q in QUESTIONS if q["kind"] == "book")
    assert all(q["pages"] for q in QUESTIONS if q["kind"] == "check")


@pytest.mark.parametrize("kind, tools, right", [
    ("book", ["search_pdf"], True),
    ("book", ["search_pdf", "search_pdf"], True),  # looking twice is fine
    ("book", ["search_pdf", "web_lookup"], False),
    ("book", [], False),
    ("missing", ["search_pdf", "web_lookup"], True),
    ("missing", ["web_lookup"], False),
    ("calculator", ["calculator"], True),
    ("web", ["web_lookup"], True),
])
def test_right_tools(kind, tools, right):
    assert right_tools({"kind": kind}, tools) is right


def test_an_answer_needs_every_fact_in_one_of_its_wordings():
    question = {"kind": "book", "facts": ["BitKeeper", "2005|five"]}
    assert has_facts(question, {"text": "They left bitkeeper in 2005.", "sources": []})
    assert not has_facts(question, {"text": "They left BitKeeper.", "sources": []})


def test_a_question_the_book_cannot_answer_must_say_so_and_name_a_web_page():
    question = {"kind": "missing", "facts": ["cloud"]}
    web = [{"kind": "web"}]
    assert has_facts(question, {"text": f"{NOT_IN_PDF}\n\nA cloud computer.", "sources": web})
    assert not has_facts(question, {"text": "A cloud computer.", "sources": web})
    assert not has_facts(question, {"text": f"{NOT_IN_PDF}\n\nA cloud computer.", "sources": []})


def test_answers_are_kept_when_another_question_fails(tmp_path):
    def ask(question):
        if question == "One?":
            raise RuntimeError("limit")
        return Answer("Yes.", [], [])

    path = tmp_path / "results.json"
    with pytest.raises(RuntimeError, match="limit"):
        run_questions([{"id": "q1", "question": "One?"}, {"id": "q2", "question": "Two?"}], path, ask)
    assert [r["id"] for r in json.loads(path.read_text(encoding="utf-8"))] == ["q2"]


def test_a_second_run_asks_only_what_is_missing(tmp_path):
    path = tmp_path / "results.json"
    path.write_text(json.dumps([{"id": "q1"}]), encoding="utf-8")
    asked = []

    def ask(question):
        asked.append(question)
        return Answer("Yes.", ["web_lookup"], [Source(1, "web", "A long text", title="T", url="https://a.example")])

    questions = [{"id": "q1", "kind": "web", "question": "One?"}, {"id": "q2", "kind": "web", "question": "Two?"}]
    run_questions(questions, path, ask)
    assert asked == ["Two?"]
    first, second = json.loads(path.read_text(encoding="utf-8"))
    assert (first["id"], second["id"], second["text"]) == ("q1", "q2", "Yes.")
    assert "A long text" not in path.read_text(encoding="utf-8")  # web text is not ours to publish
