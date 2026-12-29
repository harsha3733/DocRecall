"""Chat with the book in the terminal. Run: uv run --env-file .env python -m docrecall.ask"""

from pathlib import Path

from docrecall.agent import ask
from docrecall.ingest import load_document
from docrecall.models import LimitReached

if __name__ == "__main__":
    book = load_document(Path(__file__).parent.parent / "book")
    history = []
    print(f"Ask about {book.title}. Press Enter on an empty line to stop.")
    while question := input("\nYou: ").strip():
        try:
            answer = ask(question, history, book, on_event=lambda event: print(f"  {event}"))
        except LimitReached as limit:
            print(limit)
            continue
        history.append((question, answer.text))
        print(f"\n{answer.text}\n\n  Tools: {', '.join(answer.tools) or 'none'}")
        for s in answer.sources:
            print(f"  [{s.number}] page {s.page}" if s.kind == "pdf" else f"  [{s.number}] {s.title} - {s.url}")
