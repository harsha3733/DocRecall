"""Measures DocRecall: does it find the right page, pick the right tool, and give the right facts?

Search only, free with the local model: uv run --env-file .env python -m evaluation.evaluate --search
Everything: uv run --env-file .env python -m evaluation.evaluate
Answers are kept in results.json, and a second run asks only what is missing. Delete the file to start again.
"""

import json
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from docrecall.agent import NOT_IN_PDF, Answer, ask
from docrecall.ingest import Document, load_document, search
from docrecall.models import provider

FOLDER = Path(__file__).parent
QUESTIONS = json.loads((FOLDER / "questions.json").read_text(encoding="utf-8"))
RESULTS = FOLDER / "results.json"
AT_ONCE = 4
TOOLS_FOR = {
    "book": ["search_pdf"],
    "missing": ["search_pdf", "web_lookup"],
    "calculator": ["calculator"],
    "web": ["web_lookup"],
}


def search_score(doc: Document, questions: list[dict]) -> tuple[int, list[str]]:
    """Counts the questions where a right page is among the passages found. Also returns the ids missed."""
    with_pages = [q for q in questions if q["pages"]]
    missed = [
        q["id"]
        for q in with_pages
        if not any(chunk.page in q["pages"] for chunk in search(doc, q["question"]))
    ]
    return len(with_pages) - len(missed), missed


def right_tools(question: dict, tools: list[str]) -> bool:
    """Were exactly the right tools used, in the right order? Using one twice is fine."""
    return list(dict.fromkeys(tools)) == TOOLS_FOR[question["kind"]]


def has_facts(question: dict, result: dict) -> bool:
    """Is every expected fact in the answer? "a|b" means either wording. A web answer must also say so and name a page."""
    text = result["text"].lower()
    if question["kind"] == "missing":
        if not result["text"].startswith(NOT_IN_PDF) or not any(s["kind"] == "web" for s in result["sources"]):
            return False
    return all(any(wording.lower() in text for wording in fact.split("|")) for fact in question["facts"])


def run_questions(questions: list[dict], path: Path, ask_one: Callable[[str], Answer]) -> list[dict]:
    """Asks the questions that have no saved answer yet. Saves each answer as it arrives, even if another question fails."""
    results = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    done = {r["id"] for r in results}
    order = [q["id"] for q in questions]
    failure = None
    with ThreadPoolExecutor(AT_ONCE) as pool:
        asked = {pool.submit(ask_one, q["question"]): q for q in questions if q["id"] not in done}
        for finished in as_completed(asked):
            if finished.exception():
                failure = finished.exception()
                continue
            question, answer = asked[finished], finished.result()
            # Without the passages: a web page's text is not ours to publish
            sources = [{"kind": s.kind, "place": s.page or s.url} for s in answer.sources]
            results.append({**{k: question[k] for k in ("id", "question")}, "tools": answer.tools, "text": answer.text, "sources": sources})
            results.sort(key=lambda r: order.index(r["id"]))
            path.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    if failure:
        raise failure
    return results


def report(name: str, checked: list[dict], passed: Callable[[dict], bool]) -> None:
    missed = [q["id"] for q in checked if not passed(q)]
    print(f"{name}: {len(checked) - len(missed)}/{len(checked)}, missed: {', '.join(missed) or 'none'}")


if __name__ == "__main__":
    book = load_document(FOLDER.parent / "book")
    # "book" questions were used to choose the search settings, "check" questions were not
    for kind in ("book", "check"):
        questions = [q for q in QUESTIONS if q["kind"] == kind]
        hits, missed = search_score(book, questions)
        print(f"Right page found, {kind}: {hits}/{len(questions)}, missed: {', '.join(missed) or 'none'}")
    if "--search" not in sys.argv:
        questions = [q for q in QUESTIONS if q["kind"] != "check"]  # those test only the search
        print(f"Answers by {provider().model}")
        results = {r["id"]: r for r in run_questions(questions, RESULTS, lambda text: ask(text, [], book))}
        report("Right tool", questions, lambda q: right_tools(q, results[q["id"]]["tools"]))
        with_facts = [q for q in questions if q["kind"] in ("book", "missing")]
        report("Right facts", with_facts, lambda q: has_facts(q, results[q["id"]]))
