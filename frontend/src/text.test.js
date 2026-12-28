import examples from "./examples.json";
import { bestSentence, linkCitations, litPages, safeUrl, splitAnswer } from "./text";

test("citations become links to their source, except in code", () => {
  expect(linkCitations("Use it [1][2]. `a[3]`\n```\nb[4]\n```")).toBe(
    "Use it [1](#source-1)[2](#source-2). `a[3]`\n```\nb[4]\n```",
  );
});

test("a citation on the closing line of a code block moves below it", () => {
  expect(linkCitations("1. Build:\n   ```bash\n   make\n   ``` [9][10]\n2. Next")).toBe(
    "1. Build:\n   ```bash\n   make\n   ```\n\n   [9](#source-9)[10](#source-10)\n2. Next",
  );
});

test("the sentence closest to the answer is found, with the text around it", () => {
  const passage = "Tags mark releases. You can rename a\nremote with git remote rename. The end.";
  expect(bestSentence(passage, "Run git remote rename to rename a remote")).toEqual([
    "Tags mark releases. ",
    "You can rename a\nremote with git remote rename. ",
    "The end.",
  ]);
});

test("a command block is not one long sentence", () => {
  const passage = "Reset it like this:\n$ git reset HEAD^\n$ git add README";
  expect(bestSentence(passage, "git reset HEAD^")[1]).toBe("$ git reset HEAD^\n");
});

test("nothing is highlighted when no words match", () => {
  expect(bestSentence("Cats sleep.", "volcano")).toEqual(["Cats sleep.", "", ""]);
});

test.each([
  ["https://example.com/a", true],
  ["http://example.com", true],
  ["javascript:alert(1)", false],
  ["data:text/html,x", false],
  ["", false],
])("only web links are safe: %s", (url, safe) => {
  expect(safeUrl(url)).toBe(safe);
});

test("a short first paragraph is the main point", () => {
  expect(splitAnswer("Use git mv [2].\n\nIt renames.\n\nDone.")).toEqual({ fromWeb: false, lead: "Use git mv [2].", details: "It renames.\n\nDone." });
  expect(splitAnswer("372")).toEqual({ fromWeb: false, lead: "372", details: "" });
});

test.each([
  ["a long paragraph", "word ".repeat(50).trim()],
  ["a list", "- one\n- two"],
  ["a numbered step", "1. Open it"],
  ["a code block", "```bash\ngit mv\n```"],
  ["a line that only introduces the next", "Run these commands:\n\n- one"],
])("%s is not made large", (_, text) => {
  expect(splitAnswer(text)).toEqual({ fromWeb: false, lead: "", details: text });
});

test("the API's web label is taken out of the text", () => {
  expect(splitAnswer("Not in this PDF. From the web:\n\nYes.\n\nMore.")).toEqual({ fromWeb: true, lead: "Yes.", details: "More." });
});

test("the pages just found light up, until the agent moves on to the web", () => {
  const found = { type: "found", tool: "search_pdf", places: ["1", "2", "3", "4", "5"] };
  expect(litPages([])).toEqual([]);
  expect(litPages([found, { type: "tool", tool: "search_pdf" }])).toEqual(["1", "2", "3", "4"]);
  expect(litPages([found, { type: "tool", tool: "web_lookup" }, { type: "found", tool: "web_lookup", places: ["a.example"] }])).toEqual([]);
});

test("a short sentence about the answer beats a long one that shares common words", () => {
  const passage =
    "which effectively undoes that commit and leaves the modified files unstaged. Now you can stage and commit files until you have several commits, and run git rebase when you are done.";
  const answer = "git reset moves HEAD back one commit and leaves the modified files unstaged, so you can edit, stage and commit them.";
  expect(bestSentence(passage, answer)[1]).toMatch(/^which effectively undoes/);
});

test("every sample question has its saved steps", () => {
  for (const { steps } of examples) expect(steps[0].type).toBe("tool");
});
