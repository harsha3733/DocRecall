import { createContext, useContext, useId, useState } from "react";
import Markdown from "react-markdown";
import { bestSentence, linkCitations, safeUrl } from "./text";

const TOOL_NAMES = { search_pdf: "the PDF", web_lookup: "the web" };

function describeTools(tools) {
  const searched = [...new Set(tools)].filter((tool) => TOOL_NAMES[tool]).map((tool) => TOOL_NAMES[tool]);
  const parts = searched.length ? [`Searched ${searched.join(", then ")}`] : [];
  if (tools.includes("calculator")) parts.push("Used the calculator");
  return parts.join(". ") || "Answered without a tool";
}

function Passage({ source, answer }) {
  const [before, sentence, after] = bestSentence(source.text, answer);
  return (
    <blockquote>
      {before}
      {sentence && <mark>{sentence}</mark>}
      {after}
    </blockquote>
  );
}

// Citations sit inside the Markdown, so they get the answer's state from here instead of from props
const Citations = createContext();

/** A [1] in the answer. Any other link was written by the model, so it stays plain text. */
function Citation({ href, children }) {
  const { numbers, active, point, openSource } = useContext(Citations);
  const number = Number(href?.match(/^#source-(\d+)$/)?.[1]);
  if (!numbers.includes(number)) return children;
  return (
    <button
      type="button"
      className={active === number ? "citation active" : "citation"}
      aria-label={`Source ${number}`}
      onClick={() => openSource(number)}
      {...point(number)}
    >
      {number}
    </button>
  );
}

const MARKDOWN = { components: { a: Citation }, disallowedElements: ["img"] };

export default function Answer({ answer, saved }) {
  const id = useId();
  const [active, setActive] = useState(null); // the source under the cursor, here or in the answer
  const passages = answer.sources.filter((source) => source.kind === "pdf");
  const pages = answer.sources.filter((source) => source.kind === "web");
  const sourceId = (number) => `${id}-${number}`;

  const point = (number) => ({
    onMouseEnter: () => setActive(number),
    onMouseLeave: () => setActive(null),
  });
  const row = (number) => ({ id: sourceId(number), className: active === number ? "active" : undefined, ...point(number) });

  function openSource(number) {
    const item = document.getElementById(sourceId(number));
    const passage = item.querySelector("details");
    if (passage) passage.open = true;
    item.scrollIntoView?.({ block: "nearest" });
    item.querySelector("summary, a")?.focus({ preventScroll: true });
  }

  return (
    <div className="answer">
      <Citations value={{ numbers: answer.sources.map((source) => source.number), active, point, openSource }}>
        <Markdown {...MARKDOWN}>{linkCitations(answer.text)}</Markdown>
      </Citations>
      <p className="how">
        <span>{describeTools(answer.tools)}</span>
        {saved && <span className="saved">Saved answer</span>}
      </p>
      {passages.length > 0 && (
        <section className="sources">
          <h3>PDF passages</h3>
          <ul>
            {passages.map((source) => (
              <li key={source.number} {...row(source.number)}>
                <details>
                  <summary>
                    <b>{source.number}</b> <span>Page {source.page}</span>
                  </summary>
                  <Passage source={source} answer={answer.text} />
                </details>
              </li>
            ))}
          </ul>
        </section>
      )}
      {pages.length > 0 && (
        <section className="sources">
          <h3>Web sources</h3>
          <ul>
            {pages.map(({ number, title, url }) => (
              <li key={number} {...row(number)}>
                <b>{number}</b>{" "}
                {safeUrl(url) ? (
                  <a href={url} target="_blank" rel="noreferrer">
                    <span>{title}</span> <small>{new URL(url).hostname}</small>
                  </a>
                ) : (
                  <span>{title}</span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
