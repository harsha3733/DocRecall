from docrecall.ingest import build_document
from evaluation.evaluate import QUESTIONS, search_score


def test_search_score():
    doc = build_document("Topics", [(str(n), text) for n, text in enumerate(
        ["Cats hunt mice.", "Volcanoes throw out lava.", "Invoices list money owed.",
         "Bread needs yeast.", "Trains run on rails.", "Violins have four strings.",
         "Penguins cannot fly.", "Chess has two queens.", "Rice grows in water.", "Glass is made from sand."], start=1)])
    questions = [
        {"id": "q1", "kind": "book", "question": "What comes out of a volcano?", "pages": ["2"]},
        {"id": "q2", "kind": "book", "question": "What comes out of a volcano?", "pages": ["99"]},
        {"id": "q3", "kind": "web", "question": "What is the news?", "pages": []},
    ]
    assert search_score(doc, questions) == (1, ["q2"])


def test_question_set_matches_the_design():
    kinds = [q["kind"] for q in QUESTIONS]
    assert {k: kinds.count(k) for k in kinds} == {"book": 20, "check": 10, "missing": 4, "calculator": 3, "web": 3}
    assert len({q["id"] for q in QUESTIONS}) == 40
    assert all(q["pages"] and q["facts"] for q in QUESTIONS if q["kind"] == "book")
    assert all(q["pages"] for q in QUESTIONS if q["kind"] == "check")
