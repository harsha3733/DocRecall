# Walkthrough

Each part explained in plain words, added when the part is built.

## Part 0: the layout

- `docrecall/` holds the code, `tests/` proves it works, `docs/` explains it.
- `pyproject.toml` lists the libraries the project needs. `uv` reads it and installs them.
- `.gitignore` lists what must never be committed: API keys, PDFs and temporary files.
- Branches: `main` for finished releases, `develop` for the work so far, one branch per part.

## Part 1: from PDF to searchable passages

Code: `docrecall/ingest.py`. Tests: `tests/test_ingest.py`.

A model cannot read a 500-page book for every question, so we find the few passages that matter first.

1. **Read** (`read_pages`). `pypdf` takes the text out of each page, with the page number printed on it ("iv", "55").
2. **Chunk** (`chunk_pages`). Each page is cut into pieces of 1,000 characters. Neighbours share 150 characters, so a
   sentence cut in half still appears whole in one of them. A chunk never crosses a page, so it has one page number.
3. **Embed** (`build_document`). A small model turns each chunk into 384 numbers that stand for its meaning. Texts
   with similar meanings get similar numbers. It runs on our own machine, free, through `fastembed`.
4. **Index** (`build_document`). FAISS stores those numbers. Row 7 of the index belongs to chunk 7.
5. **Search** (`search`). The question becomes 384 numbers too, and FAISS returns the 4 closest chunks.

"Lava eruption" finds a page about a volcano and molten rock, though neither word is on it. That is the difference
from an ordinary word search.

`check_upload` protects the page from bad files: over 10 MB, over 300 pages, locked, damaged or scanned. Each gives a
plain message. `save_document` and `load_document` store a finished index, so the book is prepared only once.

### Why these choices

| Choice | Instead of | Reason |
|---|---|---|
| Chunks stay inside a page | Chunks that flow across pages | The page number is always exact; a thought that crosses a page is split |
| FAISS in memory | A database such as ChromaDB | One document fits in memory and there is nothing to run |
| `fastembed` | `sentence-transformers` | Same kind of model without installing PyTorch |

### What could be better

- Cut at paragraph or heading ends instead of a fixed length.
- Combine meaning search with word search, which helps with exact commands such as `git rebase --onto`.
