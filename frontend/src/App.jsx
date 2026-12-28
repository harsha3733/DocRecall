import { useEffect, useRef, useState } from "react";
import Answer from "./Answer";
import { askQuestion, uploadPdf, wakeUp } from "./api";
import Backdrop from "./Backdrop";
import examples from "./examples.json";
import Steps from "./Steps";

const BOOK = { id: null, title: "Pro Git" };
const MAX_QUESTIONS = 10; // the same limit as docrecall/api.py

const passagesOf = (exchanges) =>
  exchanges.flatMap(({ answer }) => answer.sources.filter((source) => source.kind === "pdf").map((source) => source.text));

/** Wakes the free server as soon as the page opens. True while that takes long enough to mention. */
function useWakingUp() {
  const [waking, setWaking] = useState(false);
  useEffect(() => {
    wakeUp(() => setWaking(true))
      .catch(() => {}) // asking a question tries again and explains the problem
      .finally(() => setWaking(false));
  }, []);
  return waking;
}

export default function App() {
  const [doc, setDoc] = useState(BOOK);
  const [exchanges, setExchanges] = useState([]); // { question, answer, saved }
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(null); // the question being answered
  const [steps, setSteps] = useState([]); // what the agent has reported so far
  const [reading, setReading] = useState(null); // the newest event about the PDF being uploaded
  const [error, setError] = useState("");
  const waking = useWakingUp();
  const newest = useRef(null);

  const busy = asking !== null || reading !== null;
  const finished = exchanges.length >= MAX_QUESTIONS;
  const passages = passagesOf(exchanges.slice(-1));

  useEffect(() => {
    if (exchanges.length || asking) newest.current?.scrollIntoView?.({ block: "start" });
  }, [exchanges.length, asking]);

  function startChat(newDoc) {
    setDoc(newDoc);
    setExchanges([]);
    setError("");
  }

  async function submit(event) {
    event.preventDefault();
    const text = question.trim();
    if (!text || busy || finished) return;
    setAsking(text);
    setSteps([]);
    setQuestion("");
    setError("");
    try {
      const history = exchanges.map(({ question, answer }) => ({ question, answer: answer.text }));
      const answer = await askQuestion(text, history, doc.id, (event) => setSteps((earlier) => [...earlier, event]));
      setExchanges([...exchanges, { question: text, answer }]);
    } catch (problem) {
      setError(problem.message);
      setQuestion(text);
    }
    setAsking(null);
  }

  async function upload(event) {
    const file = event.target.files[0];
    event.target.value = ""; // so the same file can be chosen again
    if (!file) return;
    setReading({});
    setError("");
    try {
      const { document_id } = await uploadPdf(file, setReading);
      startChat({ id: document_id, title: file.name });
    } catch (problem) {
      setError(problem.message);
    }
    setReading(null);
  }

  return (
    <>
      <Backdrop passages={passages.length ? passages : passagesOf(examples)} />
      <main>
        <header>
          <h1>DocRecall</h1>
          <p className="using">
            Using <strong>{doc.title}</strong>
            {doc.id && (
              <button type="button" className="quiet" onClick={() => startChat(BOOK)} disabled={busy}>
                Back to {BOOK.title}
              </button>
            )}
          </p>
          <label className={busy ? "button lit-edge off" : "button lit-edge"}>
            Upload your own PDF
            <input type="file" accept="application/pdf,.pdf" onChange={upload} disabled={busy} />
          </label>
        </header>

        <div className="chat">
          {exchanges.length === 0 && !asking && (
            <section className="start">
              <h2>{doc.id ? "Your PDF is ready. Ask it something." : "Ask the book. See the page it came from."}</h2>
              {doc.id ? (
                <p>Every answer shows the passages it used. If your PDF doesn't have the answer, DocRecall searches the web and says so.</p>
              ) : (
                <>
                  <p>
                    DocRecall has read <cite>Pro Git</cite>, all 501 pages. If the book doesn't have the answer, it searches the web and
                    says so.
                  </p>
                  <ul className="examples">
                    {examples.map((example) => (
                      <li key={example.question}>
                        <button type="button" className="lit-edge" disabled={busy} onClick={() => setExchanges([{ ...example, saved: true }])}>
                          {example.question}
                        </button>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </section>
          )}

          {exchanges.map((exchange, i) => (
            <article key={i} ref={i === exchanges.length - 1 && !asking ? newest : null}>
              <h2 className="question">{exchange.question}</h2>
              <Answer answer={exchange.answer} saved={exchange.saved} />
            </article>
          ))}
          {asking && (
            <article ref={newest}>
              <h2 className="question">{asking}</h2>
              <Steps events={steps} title={doc.title} />
            </article>
          )}
        </div>

        <div className="ask">
          <div className="status" role="status">
            {waking && !busy && <p className="working">The free server is waking up. This takes about 30 seconds. The examples work already.</p>}
            {reading && (
              <p className="working">
                {reading.type === "waking" && "Waking up the free server first, about 30 seconds"}
                {reading.type === "reading" && `Learning your PDF: passage ${reading.done} of ${reading.total}`}
                {!reading.type && "Opening your PDF"}
                <progress value={reading.done ?? 0} max={reading.total ?? 1} />
              </p>
            )}
          </div>
          {error && <p className="error" role="alert">{error}</p>}
          {finished && <p>That was question {MAX_QUESTIONS}, the limit for one chat.</p>}
          <form onSubmit={submit} className="lit-edge">
            <input
              aria-label="Your question"
              placeholder={exchanges.length ? "Ask a follow-up" : `Ask about ${doc.title}`}
              value={question}
              maxLength={500}
              disabled={finished}
              onChange={(event) => setQuestion(event.target.value)}
            />
            <button type="submit" disabled={busy || finished || !question.trim()}>
              Ask
            </button>
          </form>
        </div>

        <footer>
          <div className="small notes">
            <span>Your text goes to Groq, and web searches go to Tavily. Don't upload private files. Up to 20 pages, 10 MB.</span>
            {exchanges.length > 0 && (
              <button type="button" className="quiet" onClick={() => startChat(doc)} disabled={busy}>
                Start a new chat
              </button>
            )}
          </div>
          <p className="small">
            <a href="https://git-scm.com/book">Pro Git</a> is by Scott Chacon and Ben Straub,{" "}
            <a href="https://creativecommons.org/licenses/by-nc-sa/3.0/">CC BY-NC-SA 3.0</a>.{" "}
            <a href="https://github.com/harsha3733/DocRecall">See the code</a>
          </p>
        </footer>
      </main>
    </>
  );
}
