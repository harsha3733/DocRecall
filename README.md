# DocRecall

An AI agent that reads your PDF, remembers it and answers from it, with the page each fact came from. If the PDF has no
answer, it says so, searches the web and lists those sources. Built with LangGraph, FastAPI and React.

**Try it: https://docrecall.onrender.com** ("Try demo" has *Pro Git*, 501 pages, already loaded). It runs on a free server that
sleeps when nobody uses it, so the first typed question can take up to a minute. The sample questions work at once.

## How it works

```
question + recent chat -> [decide] -- can answer --> answer + tools used + sources
                            ^    |
                            |    v needs a tool
                          [run one tool]  search_pdf | calculator | web_lookup
```

The model chooses a tool, reads the result and decides again, at most three times. It cites passages by number, and the
code removes any number it was never given.

## Scores

Measured on 29 December 2026 with `gpt-6-luna` and `text-embedding-3-small`, one run.

| What was checked | Score |
|---|---|
| A right page is among the 8 passages found, on questions used to choose the search settings | 17 of 20 |
| The same, on questions not used for that | 9 of 10 |
| Exactly the right tools were used | 27 of 30 |
| The answer has the expected facts, or says "Not in this PDF" and names a web page | 24 of 24 |

The three wrong tool choices were sums: the answers were right, but the agent searched the PDF first. Facts are checked by
looking for expected words, so that score does not prove that every sentence is right. The questions are in
`evaluation/questions.json` and every answer is in `evaluation/results.json`.

## What is where

| Place | What it holds |
|---|---|
| `docrecall/ingest.py` | Turns a PDF into searchable passages |
| `book/` | The prepared index of the built-in book, *Pro Git* |
| `evaluation/` | The test questions, the scoring script and the real answers |
| `.github/workflows/` | Runs the tests on every pull request |
| `docrecall/tools.py` | The calculator and web lookup |
| `docrecall/agent.py` | The LangGraph agent |
| `docrecall/models.py` | Picks the AI company by the key that is set, and talks to it |
| `docrecall/embeddings.py` | Turns text into numbers, with OpenAI or a free local model |
| `docrecall/storage.py` | Keeps chats and uploaded PDFs in Postgres for 7 days |
| `docrecall/ask.py` | Ask questions in the terminal |
| `docrecall/api.py` | The web API (FastAPI) |
| `render.yaml`, `.python-version` | How Render builds and runs the API and the page |
| `frontend/` | The web page (React) |
| `tests/` | Automated tests, one file per module |
| `docs/design.md` | What we are building and why |
| `docs/plan.md` | The build steps |
| `docs/walkthrough.md` | Each finished part explained in plain words |

## Try it in the terminal

1. Install [uv](https://docs.astral.sh/uv/), then run `uv sync`.
2. Copy `.env.example` to `.env`. Put in a free [Tavily](https://app.tavily.com) key for web search, and at least one AI key:
   OpenAI, Claude, Grok or [Groq](https://console.groq.com) (free). The first one with a value is used, in that order.
3. Run `uv run --env-file .env python -m docrecall.ask`.

## Run the API

`uv run --env-file .env uvicorn docrecall.api:app --reload`, then open http://localhost:8000/docs to see and try every request.
Chats survive a refresh only if `DATABASE_URL` in `.env` points to a Postgres database, such as a free one from [Neon](https://neon.com).

## Run the page

Start the API as above. Then, with [Node](https://nodejs.org) 22.12 or newer, run `npm install` and `npm run dev` inside `frontend/`
and open http://localhost:5173.

## Measure it

`uv run --env-file .env python -m evaluation.evaluate` prints the scores. Answers are saved in `evaluation/results.json` and only missing
ones are asked, so delete that file for a fresh run.

## Limits

- A PDF can have 100 pages, 10 MB and 400,000 characters, or 20 pages and 80,000 characters without an OpenAI key. Scanned pages have no text to read, so they are refused.
- Chats and the text of PDFs are kept for 7 days, or less if many people use it, and AI services read them. Please don't upload private files.
- 10 questions per chat. This is a courtesy, not protection: the spending limit at the AI company is what stops overuse.
- A web answer is as good as the page it found, which can be out of date.

## What I would do differently

- **Send the answer word by word.** Now it appears all at once, after a few seconds.
- **Prefer official web pages.** The agent takes the first pages it finds, and some are out of date.
- **Combine word search with meaning search.** Exact names such as `--amend` are easy to miss by meaning alone.
- **Add logins** before real use, so that a chat follows its owner and limits can hold.

## How changes are made

`main` holds finished releases. `develop` holds the work so far. Each part is built on its own branch and joins
`develop` through a pull request.

## Licence

The code is MIT. The files in `book/`, and the passages in `frontend/src/examples.json`, come from *Pro Git* by Scott Chacon and Ben Straub and stay under
CC BY-NC-SA 3.0. See `book/CREDIT.md`.
