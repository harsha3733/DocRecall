import { bestSentence, linkCitations, safeUrl } from "./text";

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
