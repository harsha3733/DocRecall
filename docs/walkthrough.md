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

`check_upload` protects the page from bad files: over 10 MB, too many pages, too much text, locked, damaged or scanned. Each gives a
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

Code: `book/build_book.py`, `evaluation/evaluate.py`. Data: `book/chunks.json`, `book/index-*.faiss`,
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
question uses different words from the book ("mark a release" against "tag"). In part 3 the agent writes its own search
words, which may help.

**Automatic tests.** `.github/workflows/tests.yml` runs all tests on GitHub for every pull request.

## Part 3: the agent

Code: `docrecall/agent.py`, `docrecall/tools.py`, `docrecall/ask.py`. Tests: `tests/test_agent.py`,
`tests/test_tools.py`.

**What makes it an agent?** Plain RAG always searches, then answers. Here the model decides what to do next, sees the
result, and decides again.

```
question -> [decide] -- can answer --> answer
              ^   |
              |   v needs a tool
            [run_tool]   search_pdf | web_lookup | calculator
```

**The LangGraph words**

- **State:** the notes passed from step to step. Ours holds the messages, the sources found, the tools used and how
  many tool calls were made (`State`).
- **Node:** a step, which is a plain function. We have two: `decide` asks the model, `run_tool` runs a tool.
- **Edge:** what comes next. After `run_tool` we always go back to `decide`. After `decide`, `next_step` looks at the
  reply: a tool request goes to `run_tool`, an answer ends the loop.

**One question, step by step:** "How do I run tests with GitHub Actions?"

1. `decide`: the model asks for `search_pdf`. It cannot run anything itself, it only writes down what it wants.
2. `run_tool`: our code searches the book and gives back 8 numbered passages.
3. `decide`: none of them answers it, so the model asks for `web_lookup`.
4. `run_tool`: Tavily returns 3 pages, numbered on from 9.
5. `decide`: the model answers and cites [9].
6. `finish`: our code adds "Not in this PDF. From the web:" and attaches the sources.

**What code guarantees, whatever the model writes**

| Risk | What the code does |
|---|---|
| It loops for ever | After 3 tool calls it gets no more tools and must answer |
| It invents a source number | Numbers we never gave are removed (`clean_citations`) |
| It invents a link | Links come from the search result, never from the model |
| It forgets to cite a web page | Every web result it was given is listed |
| It asks for a tool that does not exist | It is told so and tries again |
| A sum contains code | `calculate` accepts only numbers and arithmetic, and never runs text |
| The web search is down | It is told, and says so |
| Groq's limit is reached | Waits up to a minute, then stops with a clear message |

What code cannot guarantee: that the model searches the PDF first and answers only from it. That is an instruction, so
it is measured with the test questions.

**How it is tested without spending the limit:** `ask` takes the model as an argument. Tests pass a fake one with
scripted replies.

**Is the web lookup web scraping?** No. Scraping means our own code opens pages and picks text out of their HTML, which
breaks when a page changes and may be against a site's rules. We call Tavily, a search service made for agents: we send
a query, and it returns the title, link and useful text of matching pages as data (`web_lookup`).

### First trial with the real model

10 questions on 28 Dec 2026 with `openai/gpt-oss-120b`: 4 the plain search had missed, 1 it had found, 2 the book
cannot answer, 1 sum and 2 web questions.

- **Right tool: 10 of 10.** Both questions the book cannot answer went to the PDF first, then the web, with links.
- **The 4 questions plain search missed were all answered, from the right pages.** The agent turned "mark a release"
  into "tag release version message", and searched again when the first try was not enough. This is why an agent can
  beat a single search.
- **Correct answer: 9 of 10.** Asked for the latest Git version, it said 2.56.1. Git 2.98.0 had come out a week
  earlier, and the web pages it was given were out of date. Showing the source lets a reader check, but it does not
  make the source right.
- **One missing citation:** a detail about `.git/info/exclude` came from page 376, which it read but did not cite.
- **Cost:** 2.5 model calls and about 3,200 tokens a question on average. 100 calls a day means about 40 questions a day.
- **Speed:** 4 to 30 seconds. Most of the slow ones were waiting for the limit of 8,000 tokens a minute.
- **Found and fixed:** the model wrote a lookalike hyphen in commands, so a copied command would have failed.

Ten questions is a trial, not the final score. Part 8 runs all 30.

## Part 4: the web API

Code: `docrecall/api.py`. Tests: `tests/test_api.py`. Hosting: `render.yaml`.

The page runs in the visitor's browser and cannot hold our API keys. So the page sends requests to our API, and only
the API talks to Groq and Tavily. FastAPI turns ordinary Python functions into addresses the page can call.

| Address | Function | What it does |
|---|---|---|
| `GET /health` | `health` | Says the API is awake |
| `POST /documents` | `upload_document` | Reads a PDF and gives back an id for it |
| `POST /ask` | `ask_question` | Runs the agent from part 3 and gives back the answer, tools and sources |

**Why the reply comes in pieces.** An answer can wait up to a minute for Groq's limit, and reading a PDF is slow on a
small server. With a single reply the page would look frozen. Instead, `stream_events` runs the work in a background
thread, which puts events in a queue, and sends each one at once as a line of JSON:

```
{"type": "waiting", "seconds": 12}
{"type": "answer", "text": "...", "tools": ["search_pdf"], "sources": [...]}
```

### Why these choices

- **The page sends the chat with every question**, so the API can fall asleep and wake up in the middle of a conversation.
- **The newest 10 uploads stay in memory.** Part 7 also keeps them in a database, so a restart no longer loses them.
- **One upload is read at a time**, because the server has a tenth of a processor.
- **The model loads once, at the start.** Two visitors loading it at the same moment would need twice the memory.
- **Passages are embedded one at a time.** Measured on 100 passages: 6.0 seconds and 264 MB, against 7.2 seconds and
  299 MB in the library's usual batches.
- **Errors are plain messages.** The real cause goes to the server's log, never to the visitor.

### Measured on the laptop

A 20-page upload took 6 seconds, and the API peaked at 310 MB after that upload and two real questions. Render allows
512 MB.

### Measured on Render's free plan, 28 Dec 2026, one run each

A question took 2.4 seconds, a 3-page upload 7.5 seconds and a 20-page upload 37 seconds. A question asked during that
upload took 2.6 seconds. Render's memory chart was still empty.

After 15 quiet minutes the server sleeps. Waking and answering took 30 seconds. While it wakes, Render refuses the first
requests with error 502, so the page checks `/health` until it answers before sending anything (`wakeUp` in `api.js`).
Only a refusal is shown as "waking up". The first version said so after 1.5 seconds without a reply, and a visitor on a
slow connection saw it while the server was awake. A check without a reply for 5 seconds is given up and tried again, and
the page then says that the server is slow to answer.

Measured again on 29 December: two requests were refused, the next was kept waiting for 43 seconds, and the server was ready
after 49. So the page now says "up to a minute". An uploaded PDF still opened afterwards.

### What could be better

- **The 10-question limit is a courtesy, not protection.** The page sends the chat, so a program could send an empty
  one each time. Groq's own daily limit is what stops overuse. A real product would have logins or limits per address.
- **"Only our page" is a browser rule** (called CORS). A program that is not a browser ignores it.

## Part 5: the page

Code: `frontend/src/`. Tests: `App.test.jsx` and `text.test.js` beside it.

React builds the page from **components**: functions that return what to show. When the data they hold (their **state**)
changes, React redraws the parts that depend on it.

| File | What it does |
|---|---|
| `App.jsx` | The whole page. Holds the chat, the chosen PDF and what is going on now, and picks the screen to show |
| `Steps.jsx` | Shows what the agent is doing while the visitor waits |
| `Answer.jsx` | One answer: the main point, the details, and a card with the source behind each number |
| `Backdrop.jsx` | Connects the drifting pages to React and to the cursor |
| `pages.js` | Draws the drifting pages |
| `api.js` | Sends requests to our API and reads the events that come back |
| `text.js` | Small text helpers: citations, the main point, the sentence to highlight, the pages to light up |
| `examples.json` | Four real runs saved by `evaluation/save_examples.py`, steps included |

**The screens.** `App.jsx` shows one at a time. No PDF chosen: home. A PDF being uploaded: its progress. *Pro Git* chosen
with "Try demo": the sample questions. An uploaded PDF: "Ask away". After the first question: the chat.

**The live steps are real.** While the agent works, `ask` in `agent.py` reports each step through `on_event`: the tool
and the words it searches for, then the pages or sites it found. The API passes them on, and `Steps.jsx` puts them in
plain words: "Searching Pro Git for ...", "Reading pages 54 and 55", "Not enough there. Searching the web for ...".
A sample question replays the steps of a real saved run, 0.7 seconds apart, and its answer says "Saved run". It costs
nothing and works while the server sleeps. Anything typed is always asked for real.

**The light shows where to look.** `pages.js` draws on a canvas, about 60 times a second. While the agent works, the
pages it is reading light up and fly forward. When the answer arrives they fade, and the glow settles behind the answer.
Pointing at a source number opens its card and lights its page. The three moods are at the top of the file.

**The main point comes first.** The agent's instructions ask for one short sentence first, then the details. `splitAnswer`
shows that sentence large. If the first paragraph is long, a list or code, it stays at normal size.

**Sources are named once.** Two passages can come from one page. The line under the answer names that page once, and each
number in the answer still opens its own passage.

**What keeps it safe.** Text from PDFs, the web and the model is never run as HTML. Links written by the model stay
plain text; only links from Tavily's results work, and only `http` and `https` ones. Pictures are not loaded.

### Why these choices

- **Vite** builds the page into plain files. Render serves those for free and they never sleep, so the page opens at
  once and says "waking up" while the API starts.
- **JavaScript, not TypeScript:** eight small files, and one less thing to explain. A larger page should use TypeScript.
- **No state library or router:** there is one page.

### What could be better

- The answer appears all at once. Sending it word by word would feel faster still.
- The highlight picks the sentence sharing most uncommon words with the answer, for its length. It can miss when the answer
  uses other words.
- Reloading while an answer is being written loses that question.

## Part 6: choosing the AI by its key, and bigger PDFs

Code: `docrecall/models.py`, `docrecall/embeddings.py`. Tests: `tests/test_models.py`, `tests/test_ingest.py`.

The app has two AI jobs, and they are chosen separately.

| Job | Who does it |
|---|---|
| Writing the answers | The first key with a value: OpenAI, Claude, Grok, Groq |
| Turning text into numbers for search | OpenAI if its key has a value, otherwise a free model on our own machine |

**Choosing the company** (`provider`). `PROVIDERS` is a list with one line per company: its key, model and address. The code
walks down the list and takes the first key that is not empty. To prefer another company, move its line up.
This looks only at whether a key is there. If the chosen company is down, the app does not switch to the next one.

**One language, one translator.** OpenAI, Grok and Groq accept the same requests (`call_openai_style`). Claude has its own
form, so `call_claude` translates both ways. The agent does not know which company answers.

**Why 100 pages now.** Turning text into numbers was the slow step: 37 seconds for 20 pages on Render's small processor.
OpenAI does that work on its own servers. Without its key the limit goes back to 20 pages, and the page shows the right one
because `/health` says it.

**Questions and passages must use the same model**, or their numbers cannot be compared. So the book has two indexes.

### Measured on the laptop, 29 Dec 2026, one run each

| | Free local model | OpenAI |
|---|---|---|
| Search, 20 main questions | 16 | 17 |
| Search, 10 check questions | 9 | 9 |
| Largest upload | 20 pages in 6 seconds | 100 pages in 6.8 seconds |

One question more is within luck for a set this small. The gain is the bigger upload.

Seven questions to `gpt-6-luna` each used the right tools and took 1 to 6 seconds. For the latest Git version it repeated what
the web page said, and web pages can be out of date, as in part 3.

## Part 7: chats that survive a refresh

Code: `docrecall/storage.py`, `frontend/src/remembered.js`. Tests: `tests/test_storage.py`.

1. A new chat gets a long random id, made in the browser. The browser remembers it in `localStorage`.
2. After each answer the page sends the whole chat to `PUT /chat`, and the API saves it in Postgres.
3. After a refresh the page sends its id to `GET /chat` and gets the chat back.
4. An uploaded PDF is saved too: its passages and their numbers, not the file. If the server has restarted, the first
   question loads it again (`find_upload`).

### Measured on Render's free plan, 29 Dec 2026, one run each

A 100-page upload took 13.9 seconds and a question about it 5.5 seconds. A chat came back after a refresh.

### What is stored

Two tables, `documents` and `chats`, are created on first use. Each row has `last_used`. After 7 days without a question a row is
never shown again, and the next save deletes it.

### Why these choices

- **No logins.** The random id works like a key, so it travels in a header and not in the address, which ends up in logs.
- **Postgres on Neon** does not expire on the free plan, and is in Singapore like our server.
- **FAISS still does the searching.** Postgres can search numbers too (`pgvector`), but one PDF fits in memory, so the
  database only stores.
- **If the database is down or `DATABASE_URL` is missing**, uploads and questions still work, and the page says the answer
  could not be saved. Only a PDF that has left the server's memory cannot be opened until the database is back. The first version answered "saved" without a database, which hid a missing key on Render.

### What could be better

- A chat opens only in the browser that started it. Logins would fix that.
- Old rows are deleted when somebody saves a chat or PDF, so with no visitors they stay longer, though nobody can open them.

## Part 8: the scores

Code: `evaluation/evaluate.py`. Tests: `tests/test_evaluate.py`. Answers: `evaluation/results.json`.

There are 30 questions with known answers: 20 the book answers, 4 it cannot answer, 3 sums and 3 for the web. Ten more test
only the search. The script checks three things:

1. **Right page** (`search_score`): is a page that holds the answer among the 8 passages found?
2. **Right tool** (`right_tools`): were exactly the expected tools used, in the right order?
3. **Right facts** (`has_facts`): are the expected words in the answer? If the book has no answer, the reply must also say so
   and name a web page.

| Score | Result | Missed |
|---|---|---|
| Right page | 17 of 20, and 9 of 10 | b02, b08, b19 and k03 |
| Right tool | 27 of 30 | c01, c02, c03 |
| Right facts | 24 of 24 | none |

**The search missed three questions, yet all three answers were right.** The search score uses the visitor's own words. The
agent rewrites them first, in the words the book would use, and that finds the page.

**The three misses are the sums.** The agent searched the PDF before calculating. The answers were right, only slower.

### Why these choices

- **Expected words, not a second AI as judge.** Anyone can see why an answer passed. The weakness: it cannot notice a wrong
  sentence beside the right words, so a person should read the answers too.
- **The rules were written before the answers were seen**, and nothing was changed afterwards to raise the scores.
- **Answers are saved as they arrive**, even when another question fails, so a run can continue later without paying twice.

### What could be better

- One run is a small sample. The same questions can score a little differently next time.
- Tell the agent to skip the PDF for plain sums, then measure with new sums, because these three are now known.

### Protecting a small public server

A second reviewer read the whole project before the release and looked for ways a stranger could break it. Nobody could read
another visitor's chat, but a few small requests could have blocked the server. Each now has a limit:

| Danger | Limit | Where |
|---|---|---|
| A tiny PDF that unpacks into hundreds of megabytes, or takes minutes to read | 10 MB for each part, 100,000 drawing steps a page, 60 seconds, and reading stops at the page that passes the text limit | `UPLOAD_LIMITS`, `read_pages` in `ingest.py` |
| Huge requests held in memory | 2 MB; 4 uploads arriving at once | `RefuseBigBodies`, `receive_file` in `api.py` |
| Many questions at once using up every thread | 8 at once | `answering` in `api.py` |
| A sum whose result has 900,000 digits, sent to a paid model | Results from 10^-30 to 10^30 | `calculate` in `tools.py` |
| Filling the free database | The newest 1,000 chats and 150 PDFs | `delete_old` in `storage.py` |

An older save that arrives late no longer replaces a newer one (`save_chat`).

**What is still open:** there is no limit per visitor, so one person could use all 8 places. Limits per address or logins
would fix that.
