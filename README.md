# DocRecall

An AI agent that reads your PDF, remembers it and answers from it, with sources. Built with LangGraph.

**Status: being built.** The table shows what is done.

## How it will work

```
question + recent chat -> [decide] -- can answer --> answer + tool used + sources
                            ^    |
                            |    v needs a tool
                          [run one tool]  search_pdf | calculator | web_lookup
```

It searches the PDF first. If the PDF has no answer, it says so, searches the web and lists those sources.

## What is where

| Place | What it holds | Status |
|---|---|---|
| `docrecall/ingest.py` | Turns a PDF into searchable passages | Done |
| `book/` | The prepared index of the built-in book, *Pro Git* | Done |
| `evaluation/` | The test questions and the scoring script | Search score done, answers in part 8 |
| `.github/workflows/` | Runs the tests on every pull request | Done |
| `docrecall/tools.py` | The calculator and web lookup | Done |
| `docrecall/agent.py` | The LangGraph agent | Done |
| `docrecall/models.py` | Picks the AI company by the key that is set, and talks to it | Done |
| `docrecall/embeddings.py` | Turns text into numbers, with OpenAI or a free local model | Done |
| `docrecall/storage.py` | Keeps chats and uploaded PDFs in Postgres for 7 days | Done |
| `docrecall/ask.py` | Ask questions in the terminal | Done |
| `docrecall/api.py` | The web API (FastAPI) | Done |
| `render.yaml`, `.python-version` | How Render builds and runs the API and the page | Live |
| `frontend/` | The web page (React) | Live |
| `tests/` | Automated tests, one file per module | Every part |
| `docs/design.md` | What we are building and why | Done |
| `docs/plan.md` | The build steps | Done |
| `docs/walkthrough.md` | Each finished part explained in plain words | Grows with every part |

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

## How changes are made

`main` holds finished releases. `develop` holds the work so far. Each part is built on its own branch and joins
`develop` through a pull request.

## Licence

The code is MIT. The files in `book/`, and the passages in `frontend/src/examples.json`, come from *Pro Git* by Scott Chacon and Ben Straub and stay under
CC BY-NC-SA 3.0. See `book/CREDIT.md`.
