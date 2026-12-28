/** Turns [1] into a link to source 1. Code is left alone, because [1] in code is not a citation. */
export function linkCitations(text) {
  return text
    // The model often cites on the closing line of a code block, which would stop the block from closing
    .replace(/^([ \t]*)```[ \t]*((?:\[\d+\])+)[ \t]*$/gm, "$1```\n\n$1$2")
    .split(/(```[\s\S]*?```|`[^`\n]*`)/)
    .map((piece, i) => (i % 2 ? piece : piece.replace(/\[(\d+)\](?!\()/g, "[$1](#source-$1)")))
    .join("");
}

const FROM_WEB = "Not in this PDF. From the web:"; // the same words as NOT_IN_PDF in docrecall/agent.py
const LONGEST_LEAD = 170;

/** Splits an answer into its main point, shown large, and the details. A first paragraph that is long or not a sentence is not a main point. */
export function splitAnswer(text) {
  const fromWeb = text.startsWith(FROM_WEB);
  const body = fromWeb ? text.slice(FROM_WEB.length).trim() : text;
  const [first, ...others] = body.split(/\n\s*\n/);
  const isPoint = first.length <= LONGEST_LEAD && !first.includes("\n") && !/^(#|>|\||```|[-*+] |\d+[.)] )|:$/.test(first);
  return isPoint ? { fromWeb, lead: first, details: others.join("\n\n") } : { fromWeb, lead: "", details: body };
}

const MOST_LIT = 4; // as many as Steps.jsx names

/** The PDF pages the agent is reading now, from the events it has sent. */
export function litPages(events) {
  const last = events.findLast(({ type, tool }) => type === "found" || tool === "web_lookup");
  return last?.tool === "search_pdf" ? last.places.slice(0, MOST_LIT) : [];
}

// Words that are in every sentence, so sharing them says nothing. Shorter ones are left out by the {4,}
const COMMON = new Set(["this", "that", "with", "from", "have", "your", "will", "when", "then", "they"]);
const words = (text) => new Set(text.toLowerCase().match(/[\p{L}\d]{4,}/gu)?.filter((word) => !COMMON.has(word)));

/** Finds the sentence, or the "$ command" line, closest to the answer in words, for its length. Returns [text before, sentence, text after]. */
export function bestSentence(passage, answer) {
  const wanted = words(answer);
  const sentences = passage.match(/[\s\S]+?(?:[.!?]\s+|:\n|\n(?=\$ )|$)/g) ?? [];
  let best = -1;
  let most = 0;
  sentences.forEach((sentence, i) => {
    const own = [...words(sentence)];
    const score = own.filter((word) => wanted.has(word)).length / Math.sqrt(own.length || 1);
    if (score > most) [best, most] = [i, score];
  });
  if (best < 0) return [passage, "", ""];
  return [sentences.slice(0, best).join(""), sentences[best], sentences.slice(best + 1).join("")];
}

export const safeUrl = (url) => /^https?:\/\//i.test(url);
