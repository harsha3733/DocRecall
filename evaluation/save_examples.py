"""Saves real runs of the demo's sample questions: each step the agent took, and its answer.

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
    "What is 15% of 2,480?",
]

if __name__ == "__main__":
    book = load_document(ROOT / "book")
    examples = []
    for question in QUESTIONS:
        events = []
        answer = asdict(ask(question, [], book, on_event=events.append))
        steps = [event for event in events if event["type"] != "waiting"]
        for source in answer["sources"]:
            if source["kind"] == "web":
                source["text"] = ""  # the page shows only the title and link, and the text is not ours to publish
        examples.append({"question": question, "steps": steps, "answer": answer})
        print(f"\n{question}\n{answer['text']}\n{[(s['number'], s['page'] or s['url']) for s in answer['sources']]}")
    path = ROOT / "frontend" / "src" / "examples.json"
    path.write_text(json.dumps(examples, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
