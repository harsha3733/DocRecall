# DocRecall design: agentic RAG chatbot for PDFs

Status: approved by the owner on 28 Dec 2026, with automatic web search when the PDF has no answer.

**Changed since, on 29 Dec 2026, by the owner:** OpenAI writes the answers instead of Groq, and is paid. The first AI key with
a value decides: OpenAI, Claude, Grok, then Groq. Chats and the text of uploaded PDFs are kept for 7 days in Postgres on Neon.
Where the plan below says Groq, it describes the first version.

## Why

The result must be a link anyone can open and trust within a minute, and code the owner can
explain step by step in an interview.

## Goals

- A public page where a visitor asks questions about the book *Pro Git* straight away, or uploads their own PDF.
- Every answer from a PDF shows the passages it used, with page numbers and the relevant sentences highlighted.
- The agent chooses between searching the PDF, a calculator, a web lookup, or answering directly, and the page shows
  which it chose. It remembers the conversation.
- If the PDF does not contain the answer, it says so, searches the web, and lists the web sources below the answer.
- A README with the flow diagram, how to run it, measured scores, a demo clip and "what I'd do differently".

## Not included

Logins, several PDFs at once, scanned PDFs (no text recognition), automatic switching to a second model when one fails.

It fails even if it technically works when: scores are quoted that were not measured, a visitor meets a raw error,
an answer cites a passage that was not retrieved, or the owner cannot explain a part of the code.

## Decided by the owner

- Python and LangGraph, no LangChain code (LangGraph installs `langchain-core` underneath; that is fine).
- Groq as the model service (changed since, see the top). *Pro Git* as the built-in book.
- Architecture first, then code.

## Approaches considered for the agent

1. LangChain's ready-made agent: least code, hides the loop.
2. **LangGraph with each step drawn by us: chosen by the owner.** More code, every step visible and explainable.
3. Plain Python loop: simplest, but no agent framework to learn from.

## Facts checked on 28 Dec 2026

- Groq limits for `openai/gpt-oss-120b`: 10 requests a minute, 100 a day, 8,000 tokens a minute, 200,000 a day,
  shared by the whole account. It supports tool calls, one at a time.
- Tavily: 1,000 free credits a month, no card.
- Render free plan: 512 MB memory, 0.1 CPU, 750 hours a month; sleeps after 15 idle minutes, about a minute to wake.
- `langchain-community`, which held the FAISS connector, is discontinued, so FAISS is called directly.
- Pro Git release 2.1.450: 501 pages, about 882,000 characters, text extracted by `pypdf` in 2.4 seconds,
  1 near-empty page, printed page numbers available through `page_labels`.
- Pro Git licence: Creative Commons BY-NC-SA 3.0. Credit it, no commercial use, share adaptations alike.

## Architecture

```
PREPARED ONCE (book)   and   ON UPLOAD (visitor's PDF)
PDF -> text per page -> chunks with page label -> embeddings -> FAISS index

PER QUESTION
question + recent chat -> [decide] -- can answer --> answer + tool used + sources
                            ^    |
                            |    v needs a tool
                          [run one tool]  search_pdf | calculator | web_lookup
```

| Part | Job | Tools |
|---|---|---|
| `ingest.py` | PDF to chunks to index; save and load the book's index | pypdf, FAISS |
| `embeddings.py` | Text to numbers | OpenAI, or fastembed |
| `models.py` | Asks the first AI company whose key is set | OpenAI and Anthropic SDKs |
| `storage.py` | Keeps chats and uploads for 7 days | Postgres (Neon) |
| `tools.py` | The three tools as plain functions | FAISS, Tavily |
| `agent.py` | The LangGraph graph: `decide` and `run_tool` | LangGraph |
| `docrecall/api.py` | The web API: ask a question, upload a PDF | FastAPI |
| `frontend/` | The page, hosted separately so it opens while the API wakes up | React |
| `evaluate.py` and `questions.json` | The scores | none extra |

### Ingest
- Chunks of 500 characters with 75 overlap (changed from 1,000 and 150 after measuring, see `walkthrough.md`), never crossing a page, so each has exactly one page number.
- Embeddings: OpenAI `text-embedding-3-small`, shortened to 512 numbers. Without an OpenAI key, a small English Hugging Face
  model (`BAAI/bge-small-en-v1.5`) through `fastembed`, no PyTorch. The book has one index for each.
- The book's chunks and index are built once on the owner's machine and committed, with the book's credit and licence
  beside them. The PDF itself is not committed; the README links to it. Our code is MIT.
- Uploads: at most 10 MB, 100 pages and 400,000 characters with OpenAI, or 20 pages and 80,000 characters without. The text is kept for 7 days, the PDF file never. A PDF with almost no text is refused
  with "this looks scanned".

### Agent
- **Answer rule (decided by the owner):** any question the PDF could cover is searched in the PDF first, even if the
  model already knows the answer. If the passages don't answer it, the agent searches the web by itself. The answer
  then opens with "Not in this PDF. From the web:" and lists every web source used below it, as title and link.
  If the web has nothing useful either, it says so. `web_lookup` runs without a PDF search only when the visitor asks
  for the web or for current information. Direct answers are for greetings and questions about the chat itself.
- The model name is one setting. `decide` sends instructions, the last 4 exchanges and any tool results.
- At most 3 tool calls per question; after that the model must answer with what it has.
- `search_pdf` returns the best 8 passages, numbered. The model cites them as [1], [2]. Citations to numbers that were
  not retrieved are removed.
- `calculator` parses arithmetic only; it never runs text as code.
- `web_lookup` returns 3 short results with title and link, numbered on from the PDF passages. The page lists the ones
  cited under "Web sources", separate from "PDF passages". Links come from Tavily's result, never from the model.
- Text inside PDFs and web pages is treated as information, never as instructions. All tools only read.

### Page
```
+--------------------------------------------------------------+
| Ask a PDF                                                    |
| Using: Pro Git (Chacon, Straub)     [ Upload your own PDF ]  |
| Text is sent to Groq, and web searches to Tavily.            |
| Don't upload private files.                                  |
|--------------------------------------------------------------|
| You:  How do I rename a remote?                              |
| Bot:  Use `git remote rename old new` [1].                   |
|       Searched the PDF                                       |
|       v Sources   [1] page 55: "...highlighted sentence..."  |
|--------------------------------------------------------------|
| [ Ask a question...                                        ] |
+--------------------------------------------------------------+
```
The sketch above was the first idea. After the owner's review the page became one idea per screen:

- Home has only a headline and "Upload a PDF". "Try demo" at the top right opens *Pro Git* with sample questions.
- A sample question replays a real saved run, labelled "Saved run", so it uses none of the limit. Changing PDF clears the chat.
- The answer starts with its main point in large text. Pointing at a source number shows the page it came from.
- The highlighted sentence is the one in the cited passage closest to the answer in words, for its length.

### When something fails
- Groq per-minute limit (about one question a minute across all visitors): wait and continue by itself, showing a
  countdown, for up to 60 seconds; after that "Busy, try again in N seconds". Daily limit: "Today's free limit is used up", with the demo clip.
- Tavily fails: the agent is told the lookup failed and says so. Groq unreachable: a plain message, question kept.
- 10 questions per visitor session. Reloading the page gets around this; accepted, Groq's own limit is the backstop.
- Expected capacity: about 5,000 tokens a question, so roughly 40 questions a day in all. An estimate, to be measured.

- Sleeping app: accepted, no keep-awake trick. The portfolio puts the demo clip beside the link and says the first
  load may take a moment.

### Keys
The AI keys, `TAVILY_API_KEY` and `DATABASE_URL` live in `.env` on our machine, ignored by git, and in Render's settings when online. Only the API sees them, never the page.

## Scores

30 questions: 20 answerable from the book (with the page and the facts the answer must contain), 4 the book cannot
answer, 3 calculator, 3 web. Reported in the README:
1. Right page among the 8 passages found (20 questions, plus 10 not used for tuning; no model needed).
2. Right tool chosen (30).
3. Answer contains the expected facts, or correctly says "not in this PDF" with web sources (24).

For the 4 questions the book cannot answer, the right tools are `search_pdf` then `web_lookup`, and the right reply says
it is not in the PDF and lists at least one web source.
Real scores are published whatever they are. If score 1 is under 80%, search is tuned before publishing.

No second model acts as judge: it would cost requests and is harder to explain. The owner reads all 30 answers once.
A full run uses about 150,000 tokens, most of a day's limit, so it saves after each question and can resume.

## Order of work

1. Search only, with score 1.
2. A bare test page on the real host: memory, and time to index an upload. If it does not fit, stop and choose again.
3. Agent in the terminal on 10 questions. Pass: right tool and honest answer on at least 8. Otherwise try
   `qwen/qwen3.8-27b` (same Groq limits). If both fail, stop and review with the owner.
4. The page. 5. Full scores and README. 6. Deploy.

Automated tests, without calling Groq: chunk page numbers, calculator (including hostile input), citation clean-up,
the 3-call stop, limit messages.

## Where it lives

A new public repo, `DocRecall`, on the owner's GitHub, committing as the
GitHub no-reply identity. No employer code or data.

## Left to the builder

Prompt wording, exact chunk splitting, styling, file-level details, choice of the 30 questions (owner reviews them).
