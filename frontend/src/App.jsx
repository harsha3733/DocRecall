import { useEffect, useRef, useState } from "react";
import Answer from "./Answer";
import { askQuestion, loadChat, saveChat, uploadPdf, wakeUp } from "./api";
import Backdrop from "./Backdrop";
import examples from "./examples.json";
import { recall, remember } from "./remembered";
import Steps from "./Steps";
import { litPages } from "./text";

const BOOK = { id: null, title: "Pro Git", pages: 501 };
const MAX_QUESTIONS = 10; // the same limit as docrecall/api.py
const MAX_UPLOAD_MB = 10; // the same limit as docrecall/ingest.py
const REPLAY_PAUSE = 700; // milliseconds between the steps of a saved run

/** Wakes the free server as soon as the page opens. Delay says why that takes long, while it does. */
function useServer() {
  const [delay, setDelay] = useState("");
  const [maxPages, setMaxPages] = useState(20); // the lower of the two limits, until the server answers
  useEffect(() => {
    wakeUp(setDelay)
      .then((health) => health.max_pages && setMaxPages(health.max_pages))
      .catch(() => {}) // asking a question tries again and explains the problem
      .finally(() => setDelay(""));
  }, []);
  return { delay, maxPages };
}

/** Calls onFile with a file dropped anywhere on the page. */
function useDroppedFile(onFile) {
  useEffect(() => {
    const allow = (event) => event.preventDefault(); // or the browser would open the file itself
    const drop = (event) => {
      event.preventDefault();
      onFile(event.dataTransfer.files[0]);
    };
    window.addEventListener("dragover", allow);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragover", allow);
      window.removeEventListener("drop", drop);
    };
  });
}

/** Shows the steps of a saved run again, at a pace a person can follow. */
async function replay({ steps, answer }, onEvent) {
  for (const step of steps) {
    await new Promise((next) => setTimeout(next, REPLAY_PAUSE));
    onEvent(step);
  }
  await new Promise((next) => setTimeout(next, REPLAY_PAUSE));
  return answer;
}

function UploadButton({ className, label = "Upload a PDF", children = label, onFile, disabled }) {
  function choose(event) {
    onFile(event.target.files[0]);
    event.target.value = ""; // so the same file can be chosen again
  }
  return (
    <label className={className}>
      {children}
      <input type="file" accept="application/pdf,.pdf" aria-label={label} onChange={choose} disabled={disabled} />
    </label>
  );
}

function Reading({ reading }) {
  const percent = reading.total ? Math.round((100 * reading.done) / reading.total) : 0;
  return (
    <section className="middle">
      <div className="huge count" role="progressbar" aria-label={`Reading ${reading.name}`} aria-valuenow={percent}>
        {percent}%
      </div>
      <p>{reading.message ?? `Reading ${reading.name}`}</p>
    </section>
  );
}

function Home({ onFile, maxPages }) {
  return (
    <section className="middle">
      <h1 className="huge">
        Ask your PDF <br />
        anything
      </h1>
      <p>Get the answer, and the page it came from. If it isn't in there, DocRecall looks on the web and tells you so.</p>
      <UploadButton className="button main" onFile={onFile} />
      <p className="small">Or drop it anywhere. Up to {maxPages} pages, {MAX_UPLOAD_MB} MB. Its text and your chat are kept for 7 days, and outside AI services read them, so please don't use private files.</p>
    </section>
  );
}

function DemoStart({ onPick }) {
  return (
    <section className="middle">
      <h1 className="huge long">It has read this book</h1>
      <p>
        <a href="https://git-scm.com/book">Pro Git</a>, {BOOK.pages} pages about Git. Ask it something, or try one of these.
      </p>
      <ul className="samples">
        {examples.map((example) => (
          <li key={example.question}>
            <button type="button" onClick={() => onPick(example)}>
              {example.question}
            </button>
          </li>
        ))}
      </ul>
      <p className="small">
        By Scott Chacon and Ben Straub, <a href="https://creativecommons.org/licenses/by-nc-sa/3.0/">CC BY-NC-SA 3.0</a>
      </p>
    </section>
  );
}

function PdfReady({ title }) {
  return (
    <section className="middle">
      <h1 className="huge">
        Read it. <br />
        Ask away
      </h1>
      <p>DocRecall now knows {title}.</p>
    </section>
  );
}

export default function App() {
  const [chat, setChat] = useState(null); // { id, doc }, or null on the home screen
  const [restoring, setRestoring] = useState(() => recall() !== null); // opening the chat from before a refresh
  const [exchanges, setExchanges] = useState([]); // { question, answer, saved }
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(null); // the question being answered
  const [steps, setSteps] = useState([]); // what the agent has reported so far
  const [reading, setReading] = useState(null); // the PDF being uploaded: its name and the newest event about it
  const [pointedPage, setPointedPage] = useState(null); // the page of the source being looked at
  const [error, setError] = useState("");
  const { delay, maxPages } = useServer();
  const newest = useRef(null);

  const doc = chat?.doc;
  const isBook = doc?.id === null;
  const busy = asking !== null || reading !== null || restoring;
  const finished = exchanges.length >= MAX_QUESTIONS;
  const chatting = exchanges.length > 0 || asking !== null;

  useEffect(() => {
    if (chatting) newest.current?.scrollIntoView?.({ block: "start" });
  }, [exchanges.length, asking, chatting]);

  useEffect(() => {
    const last = recall();
    if (!last) return;
    loadChat(last)
      .then((saved) => {
        if (!saved && last.asked) {
          remember(null);
          throw new Error("Your last chat is no longer kept. Chats are deleted after 7 days.");
        }
        setChat(last);
        setExchanges(saved ?? []);
      })
      .catch((problem) => setError(problem.message))
      .finally(() => setRestoring(false));
  }, []);

  /** Starts an empty chat about a document, or goes home when there is none. */
  function open(newDoc) {
    const newChat = newDoc && { id: crypto.randomUUID(), doc: newDoc };
    setChat(newChat);
    remember(newChat);
    setExchanges([]);
    setPointedPage(null);
    setError("");
  }

  /** Shows the steps while getAnswer works, then adds its answer to the chat. */
  async function answerQuestion(text, getAnswer, saved = false) {
    setAsking(text);
    setSteps([]);
    setQuestion("");
    setError("");
    try {
      const answer = await getAnswer((event) => setSteps((earlier) => [...earlier, event]));
      const all = [...exchanges, { question: text, answer, saved }];
      setExchanges(all);
      saveChat(chat, all)
        .then(() => recall()?.id === chat.id && remember({ ...chat, asked: true }))
        .catch(() => recall()?.id === chat.id && setError("This answer could not be saved, so a refresh may lose it."));
    } catch (problem) {
      setError(problem.message);
      setQuestion(text);
    }
    setAsking(null);
  }

  function submit(event) {
    event.preventDefault();
    const text = question.trim();
    if (!text || busy || finished) return;
    const history = exchanges.map(({ question, answer }) => ({ question, answer: answer.text }));
    answerQuestion(text, (onEvent) => askQuestion(text, history, doc.id, onEvent));
  }

  async function upload(file) {
    if (!file || busy) return;
    if (file.size > MAX_UPLOAD_MB * 1024 * 1024) {
      setError(`This PDF is larger than ${MAX_UPLOAD_MB} MB.`);
      return;
    }
    const { name } = file;
    setReading({ name });
    setError("");
    try {
      const { document_id, pages } = await uploadPdf(file, (event) => setReading({ name, ...event }));
      open({ id: document_id, title: name, pages });
    } catch (problem) {
      setError(problem.message);
    }
    setReading(null);
  }
  useDroppedFile(upload);

  let mood = "calm";
  if (busy) mood = "working";
  else if (chatting) mood = "answered";
  const lit = asking !== null ? litPages(steps) : pointedPage ? [pointedPage] : [];

  return (
    <>
      <Backdrop mood={mood} lit={lit} pageCount={doc?.pages ?? BOOK.pages} />
      <header>
        <button type="button" className="logo" onClick={() => open(null)} disabled={busy}>
          DocRecall
        </button>
        {isBook ? (
          <UploadButton className="button" onFile={upload} disabled={busy} />
        ) : (
          <button type="button" className="button" onClick={() => open(BOOK)} disabled={busy}>
            Try demo
          </button>
        )}
      </header>

      <main>
        {reading && <Reading reading={reading} />}
        {restoring && (
          <section className="middle">
            <p role="status">{delay || "Opening your chat"}</p>
          </section>
        )}
        {!restoring && !reading && !doc && <Home onFile={upload} maxPages={maxPages} />}
        {!reading && isBook && !chatting && (
          <DemoStart onPick={(example) => answerQuestion(example.question, (onEvent) => replay(example, onEvent), true)} />
        )}
        {!reading && doc?.id && !chatting && <PdfReady title={doc.title} />}
        {!reading && chatting && (
          <div className="chat">
            {exchanges.map((exchange, i) => (
              <article key={i} ref={i === exchanges.length - 1 && !asking ? newest : null}>
                <h2 className="question">{exchange.question}</h2>
                <Answer answer={exchange.answer} saved={exchange.saved} onPoint={setPointedPage} />
              </article>
            ))}
            {asking && (
              <article ref={newest}>
                <h2 className="question">{asking}</h2>
                <Steps events={steps} title={doc.title} />
              </article>
            )}
          </div>
        )}
      </main>

      <div className="bottom">
        {error && <p role="alert">{error}</p>}
        {doc && delay && !busy && <p role="status">{delay}</p>}
        {finished && (
          <p>
            That was question {MAX_QUESTIONS}, the limit for one chat.{" "}
            <button type="button" className="textlink" onClick={() => open(doc)}>
              Start a new chat
            </button>
          </p>
        )}
        {doc && !reading && (
          <form onSubmit={submit}>
            <UploadButton className="round" label="Upload another PDF" onFile={upload} disabled={busy}>
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M12 5v14M5 12h14" />
              </svg>
            </UploadButton>
            <input
              aria-label="Your question"
              placeholder={exchanges.length ? "Ask a follow-up" : "Ask anything"}
              value={question}
              maxLength={500}
              disabled={finished}
              onChange={(event) => setQuestion(event.target.value)}
            />
            <button type="submit" className="round send" aria-label="Ask" disabled={busy || finished || !question.trim()}>
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M12 19V5M6 11l6-6 6 6" />
              </svg>
            </button>
          </form>
        )}
      </div>
    </>
  );
}
