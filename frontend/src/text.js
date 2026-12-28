/** Turns [1] into a link to source 1. Code is left alone, because [1] in code is not a citation. */
export function linkCitations(text) {
  return text
    // The model often cites on the closing line of a code block, which would stop the block from closing
    .replace(/^([ \t]*)```[ \t]*((?:\[\d+\])+)[ \t]*$/gm, "$1```\n\n$1$2")
    .split(/(```[\s\S]*?```|`[^`\n]*`)/)
    .map((piece, i) => (i % 2 ? piece : piece.replace(/\[(\d+)\](?!\()/g, "[$1](#source-$1)")))
    .join("");
}

const words = (text) => new Set(text.toLowerCase().match(/[\p{L}\d]{3,}/gu));

/** Finds the sentence, or the "$ command" line, sharing most words with the answer. Returns [text before, sentence, text after]. */
export function bestSentence(passage, answer) {
  const wanted = words(answer);
  const sentences = passage.match(/[\s\S]+?(?:[.!?]\s+|:\n|\n(?=\$ )|$)/g) ?? [];
  let best = -1;
  let most = 0;
  sentences.forEach((sentence, i) => {
    const shared = [...words(sentence)].filter((word) => wanted.has(word)).length;
    if (shared > most) [best, most] = [i, shared];
  });
  if (best < 0) return [passage, "", ""];
  return [sentences.slice(0, best).join(""), sentences[best], sentences.slice(best + 1).join("")];
}

export const safeUrl = (url) => /^https?:\/\//i.test(url);
