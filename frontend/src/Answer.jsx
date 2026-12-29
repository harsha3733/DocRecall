import { createContext, Fragment, useContext, useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import { bestSentence, linkCitations, safeUrl, splitAnswer } from "./text";

const CLOSE_DELAY = 200; // time to move the cursor from a number to its card

const nameOf = (source) => {
  if (source.kind === "pdf") return `Page ${source.page}`;
  return safeUrl(source.url) ? new URL(source.url).hostname : source.title;
};

function WebLink({ source, children }) {
  if (!safeUrl(source.url)) return children;
  return (
    <a href={source.url} title={source.title} target="_blank" rel="noreferrer">
      {children}
    </a>
  );
}

// Citations sit inside the Markdown, so they get what they need from here instead of from props
const Citations = createContext();

/** A [4] in the answer, shown as 1 if it is the first source. Any other link was written by the model, so it stays plain text. */
function Citation({ href, children }) {
  const { sources, open, handlers } = useContext(Citations);
  const index = sources.findIndex(({ number }) => href === `#source-${number}`);
  if (index < 0) return children;
  const source = sources[index];
  return (
    <button
      type="button"
      className={open?.source === source ? "citation active" : "citation"}
      aria-label={`Source ${index + 1}`}
      aria-expanded={open?.source === source}
      {...handlers(source)}
    >
      {index + 1}
    </button>
  );
}

const MARKDOWN = { components: { a: Citation }, disallowedElements: ["img"] };

/** The source behind a number: its page with the closest sentence marked, or its web page. */
function SourceCard({ source, answer, top, pinned, ...hover }) {
  const card = useRef(null);
  useEffect(() => {
    if (!pinned) card.current.querySelector("mark")?.scrollIntoView?.({ block: "nearest" });
    else {
      card.current.focus({ preventScroll: true });
      card.current.scrollIntoView?.({ block: "nearest" });
    }
  }, [source, pinned]);

  const [before, sentence, after] = bestSentence(source.text, answer);
  return (
    <div className="card" role="region" aria-label={nameOf(source)} tabIndex={-1} ref={card} style={{ "--top": `${top}px` }} {...hover}>
      <h3>{nameOf(source)}</h3>
      {source.kind === "pdf" ? (
        <blockquote>
          {before}
          {sentence && <mark>{sentence}</mark>}
          {after}
        </blockquote>
      ) : (
        <p>
          <WebLink source={source}>{source.title}</WebLink>
        </p>
      )}
    </div>
  );
}

/** Which source card is open. Pointing at a number shows it for a moment, a click keeps it. */
function useSourceCard(onPoint) {
  const [open, setOpen] = useState(null); // { source, top, pinned }
  const answer = useRef(null);
  const button = useRef(null); // the one that opened the card
  const closing = useRef(null);

  function show(source, element, pinned) {
    clearTimeout(closing.current);
    button.current = element;
    const top = element.getBoundingClientRect().bottom - answer.current.getBoundingClientRect().top;
    setOpen({ source, top, pinned });
    onPoint(source.kind === "pdf" ? source.page : null);
  }
  function close() {
    clearTimeout(closing.current);
    setOpen(null);
    onPoint(null);
  }
  const stay = () => clearTimeout(closing.current);
  const leave = () => {
    if (!open?.pinned) closing.current = setTimeout(close, CLOSE_DELAY);
  };

  useEffect(() => () => clearTimeout(closing.current), []);
  useEffect(() => {
    if (!open) return;
    const onKey = (event) => {
      if (event.key !== "Escape") return;
      if (open.pinned) button.current.focus();
      close();
    };
    const onPress = (event) => {
      if (!event.target.closest?.(".card, .citation, .page")) close();
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPress);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPress);
    };
  });

  const handlers = (source) => ({
    onMouseEnter: (event) => !open?.pinned && show(source, event.currentTarget, false),
    onMouseLeave: leave,
    onClick: (event) => show(source, event.currentTarget, true),
  });
  return { answer, open, handlers, hover: { onMouseEnter: stay, onMouseLeave: leave } };
}

function From({ answer, handlers }) {
  const { tools } = answer;
  // Two passages can come from one page. Name it once: the numbers in the answer open each passage
  const sources = answer.sources.filter((s, i, all) => s.kind !== "pdf" || all.findIndex((other) => other.page === s.page) === i);
  if (!sources.length) return tools.includes("calculator") ? "Worked out with the calculator" : "No source to show for this answer";
  return sources.map((source, i) => (
    <Fragment key={source.number}>
      {i === 0 ? "From " : i === sources.length - 1 ? " and " : ", "}
      {source.kind === "pdf" ? (
        <button type="button" className="textlink page" {...handlers(source)}>
          {nameOf(source)}
        </button>
      ) : (
        <WebLink source={source}>{nameOf(source)}</WebLink>
      )}
    </Fragment>
  ));
}

export default function Answer({ answer, saved, onPoint }) {
  const { fromWeb, lead, details } = splitAnswer(answer.text);
  const card = useSourceCard(onPoint);

  return (
    <div className="answer" ref={card.answer}>
      {fromWeb && <p className="web">This isn't in the PDF, so DocRecall looked on the web.</p>}
      <Citations value={{ sources: answer.sources, open: card.open, handlers: card.handlers }}>
        {lead && (
          <div className="lead">
            <Markdown {...MARKDOWN}>{linkCitations(lead)}</Markdown>
          </div>
        )}
        <Markdown {...MARKDOWN}>{linkCitations(details)}</Markdown>
      </Citations>
      <p className="from">
        <From answer={answer} handlers={card.handlers} />
        {saved && <span className="saved">Saved run</span>}
      </p>
      {card.open && <SourceCard {...card.open} answer={answer.text} {...card.hover} />}
    </div>
  );
}
