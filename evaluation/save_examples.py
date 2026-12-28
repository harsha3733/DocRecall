"""Saves real answers for the example questions on the page.

Run: uv run --env-file .env python -m evaluation.save_examples
"""

import json
from dataclasses import asdict
from pathlib import Path

from docrecall.agent import ask
from docrecall.ingest import load_document

ROOT = Path(__file__).parent.parent
QUESTIONS = [
    "How do I undo my last commit but keep the changes?",
    "When should I not use rebase?",
    "How do I run my tests with GitHub Actions?",  # not in the book, so this one shows the web search
]

if __name__ == "__main__":
    book = load_document(ROOT / "book")
    examples = []
    for question in QUESTIONS:
        answer = asdict(ask(question, [], book, on_event=print))
        for source in answer["sources"]:
            if source["kind"] == "web":
                source["text"] = ""  # the page shows only the title and link, and the text is not ours to publish
        examples.append({"question": question, "answer": answer})
        print(f"\n{question}\n{answer['text']}\n{[(s['number'], s['page'] or s['url']) for s in answer['sources']]}")
    path = ROOT / "frontend" / "src" / "examples.json"
    path.write_text(json.dumps(examples, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
