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
2. **Chunk** (`chunk_pages`). Each page is cut into pieces of 500 characters. Neighbours share 75 characters, so a
   sentence cut in half still appears whole in one of them. A chunk never crosses a page, so it has one page number.
3. **Embed** (`build_document`). A small model turns each chunk into 384 numbers that stand for its meaning. Texts
   with similar meanings get similar numbers. It runs on our own machine, free, through `fastembed`.
4. **Index** (`build_document`). FAISS stores those numbers. Row 7 of the index belongs to chunk 7.
5. **Search** (`search`). The question becomes 384 numbers too, and FAISS returns the 8 closest chunks.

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
- Combine meaning search with word search. Part 2 measured this: at most one more question right, so it was left out.

## Part 2: the book and the search score

Code: `book/build_book.py`, `evaluation/evaluate.py`. Data: `book/chunks.json`, `book/index.faiss`,
`evaluation/questions.json`.

**The book.** *Pro Git* is prepared once on our machine and the result is saved in `book/`, so visitors don't wait.
`book/CREDIT.md` names the authors and the licence.

**The questions.** 20 questions the book answers, each with the pages that hold the answer. The pages were found by
reading and plain word matching, not with our own search, so the test cannot favour it. They are worded as a person
would ask, not in the book's words. Later parts use 10 more: 4 the book cannot answer, 3 sums and 3 web questions.

**The score.** For each question, is a page with the answer among the passages found?
Run it with `uv run python -m evaluation.evaluate --search`.

### How the search was chosen

The first version scored 12 of 20. We measured the usual fixes instead of guessing. The last column has 10 extra
questions, written before the settings were compared, to check that a gain is not just luck on the first 20.

| Search | Text sent per question | Main | Extra |
|---|---|---|---|
| 1,000 characters, 4 results (first version) | 4,000 | 12/20 | not run |
| Exact words only | 4,000 | 7/20 | not run |
| Re-ranking: a second model re-sorts the top 20, 2.8 s a question | 4,000 | 12/20 | not run |
| Section title added to each passage, 4 results | 4,000 | 12/20 | 8/10 |
| 500 characters, 8 results | 4,000 | 15/20 | 9/10 |
| **500 characters, 8 results, the model's search instruction** | 4,000 | **16/20** | **9/10** |
| The same plus word search | 4,000 | 17/20 | 9/10 |

Why the chosen one: small passages are about one thing, so their numbers describe them better, and 8 of them cost the
model no more text than 4 large ones. The "search instruction" is a short sentence this embedding model was trained to
see before a question. Word search gained one question at most, which is within luck for a set this small.

**Be honest about it:** the settings were picked using the 20 questions, so 16/20 is slightly flattering. The 10 extra
questions are the fairer check, but 10 is a small number.

**Still missed:** ignoring files, marking a release, submodules in one command, and where hooks go. In each, the
question uses different words from the book ("mark a release" against "tag"). In part 4 the agent writes its own search
words, which may help.

**Automatic tests.** `.github/workflows/tests.yml` runs all tests on GitHub for every pull request.
