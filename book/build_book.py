"""Prepares the built-in book once, so visitors don't wait. Run: uv run --env-file .env python -m book.build_book progit.pdf"""

import sys
from pathlib import Path

from docrecall.ingest import build_document, read_pages, save_document

if __name__ == "__main__":
    pages = read_pages(Path(sys.argv[1]).read_bytes())
    document = build_document("Pro Git", pages)
    save_document(document, Path(__file__).parent)
    print(f"{len(pages)} pages, {len(document.chunks)} passages")
