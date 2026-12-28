"""Measures DocRecall. Search only, no model needed: uv run python -m evaluation.evaluate --search"""

import json
import sys
from pathlib import Path

from docrecall.ingest import Document, load_document, search

FOLDER = Path(__file__).parent
QUESTIONS = json.loads((FOLDER / "questions.json").read_text(encoding="utf-8"))


def search_score(doc: Document, questions: list[dict]) -> tuple[int, list[str]]:
    """Counts the questions where a right page is among the passages found. Also returns the ids missed."""
    with_pages = [q for q in questions if q["pages"]]
    missed = [
        q["id"]
        for q in with_pages
        if not any(chunk.page in q["pages"] for chunk in search(doc, q["question"]))
    ]
    return len(with_pages) - len(missed), missed


if __name__ == "__main__":
    if "--search" not in sys.argv:
        sys.exit("Usage: uv run python -m evaluation.evaluate --search")
    book = load_document(FOLDER.parent / "book")
    # "book" questions were used to choose the search settings, "check" questions were not
    for kind in ("book", "check"):
        questions = [q for q in QUESTIONS if q["kind"] == kind]
        hits, missed = search_score(book, questions)
        print(f"{kind}: {hits}/{len(questions)}, missed: {', '.join(missed) or 'none'}")
