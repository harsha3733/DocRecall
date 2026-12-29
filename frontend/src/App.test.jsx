import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import App from "./App";
import examples from "./examples.json";

const PDF_ANSWER = {
  type: "answer",
  text: "Use `git remote rename` [1].",
  tools: ["search_pdf"],
  sources: [{ number: 1, kind: "pdf", page: "54", text: "Other words. Use git remote rename here.", title: "", url: "" }],
};

let replies; // address -> a function that gives the Response
let sent; // every request except /health and /chat

function stream(...events) {
  // Cut in the middle of a line, as a network may do
  const text = events.map((e) => JSON.stringify(e) + "\n").join("");
  const bytes = new TextEncoder().encode(text);
  return new Response(
    new ReadableStream({
      start(controller) {
        controller.enqueue(bytes.slice(0, 9));
        controller.enqueue(bytes.slice(9));
        controller.close();
      },
    }),
  );
}

const refuse = (status, detail) => new Response(JSON.stringify({ detail }), { status });

beforeEach(() => {
  HTMLCanvasElement.prototype.getContext = () => null; // jsdom cannot draw
  sent = [];
  localStorage.clear();
  let kept = null; // what the server has saved
  replies = {
    "/health": () => new Response("{}"),
    "/ask": () => stream(PDF_ANSWER),
    "/chat": ({ method, body }) => {
      if (method === "PUT") kept = JSON.parse(body).exchanges;
      return method === "PUT" ? new Response(null, { status: 204 }) : new Response(JSON.stringify({ exchanges: kept }));
    },
  };
  vi.stubGlobal("fetch", async (url, options) => {
    const path = new URL(url).pathname;
    if (path !== "/health" && path !== "/chat") sent.push({ path, body: options.body });
    return replies[path](options);
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function ask(question) {
  await userEvent.type(screen.getByLabelText("Your question"), question + "{Enter}");
}

/** Opens the page and goes to the demo, where questions are about Pro Git. */
async function openDemo() {
  const page = render(<App />);
  await userEvent.click(screen.getByRole("button", { name: "Try demo" }));
  return page;
}

const findAnswer = () => screen.findByRole("button", { name: "Page 54" });

async function upload(name = "notes.pdf") {
  await userEvent.upload(screen.getByLabelText("Upload a PDF"), new File(["x"], name, { type: "application/pdf" }));
}

test("home offers an upload and the demo, and no questions", async () => {
  render(<App />);
  expect(screen.getByRole("heading", { name: /Ask your PDF/ })).toBeTruthy();
  expect(screen.getByLabelText("Upload a PDF")).toBeTruthy();
  expect(screen.queryByText(examples[0].question)).toBeNull();
  expect(screen.queryByLabelText("Your question")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Try demo" }));
  expect(screen.getByRole("button", { name: examples[0].question })).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "DocRecall" }));
  expect(screen.getByRole("heading", { name: /Ask your PDF/ })).toBeTruthy();
});

test("home names the page limit the server has", async () => {
  replies["/health"] = () => new Response('{"max_pages":100}');
  render(<App />);
  expect(await screen.findByText(/Up to 100 pages/)).toBeTruthy();
});

test("the main point stands out, and the details follow", async () => {
  replies["/ask"] = () => stream({ ...PDF_ANSWER, text: "Rename it with one command [1].\n\nThen check the list." });
  const { container } = await openDemo();
  await ask("How?");
  await findAnswer();
  expect(container.querySelector(".lead").textContent).toBe("Rename it with one command 1.");
  expect(screen.getByText("Then check the list.").closest(".lead")).toBeNull();
});

test("a source shows its page with the sentence marked, until Escape", async () => {
  // The model may cite only its 7th source. The reader sees 1.
  replies["/ask"] = () => stream({ ...PDF_ANSWER, text: "Use `git remote rename` [7].", sources: [{ ...PDF_ANSWER.sources[0], number: 7 }] });
  await openDemo();
  await ask("How?");
  const citation = await screen.findByRole("button", { name: "Source 1" });
  expect(citation.textContent).toBe("1");
  await userEvent.hover(citation);
  expect(within(screen.getByRole("region", { name: "Page 54" })).getByText("Use git remote rename here.", { selector: "mark" })).toBeTruthy();
  await userEvent.unhover(citation);
  await waitFor(() => expect(screen.queryByRole("region")).toBeNull());
  await userEvent.click(citation);
  await userEvent.unhover(citation);
  await new Promise((next) => setTimeout(next, 300));
  expect(screen.getByRole("region", { name: "Page 54" })).toBeTruthy(); // a click keeps it open
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("region")).toBeNull();
});

test("a follow-up sends the chat so far", async () => {
  await openDemo();
  await ask("First?");
  await findAnswer();
  await ask("And back?");
  await waitFor(() => expect(sent).toHaveLength(2));
  expect(JSON.parse(sent[1].body)).toEqual({
    question: "And back?",
    history: [{ question: "First?", answer: PDF_ANSWER.text }],
    document_id: null,
  });
});

test("web sources are links, and unsafe ones are only text", async () => {
  const web = (number, title, url) => ({ number, kind: "web", page: "", text: "", title, url });
  replies["/ask"] = () =>
    stream({ ...PDF_ANSWER, text: "Not in this PDF. From the web:\n\nYes [1].", tools: ["search_pdf", "web_lookup"], sources: [web(1, "Good", "https://a.example/x"), web(2, "**Bad**", "javascript:alert(1)")] });
  await openDemo();
  await ask("How?");
  expect((await screen.findByRole("link", { name: "a.example" })).href).toBe("https://a.example/x");
  expect(screen.getAllByRole("link")).toHaveLength(1);
  expect(screen.getByText(/\*\*Bad\*\*/)).toBeTruthy();
  expect(screen.getByText("This isn't in the PDF, so DocRecall looked on the web.")).toBeTruthy();
  expect(screen.queryByText(/From the web:/)).toBeNull();
});

test("HTML, links and pictures written by the model do not work", async () => {
  replies["/ask"] = () =>
    stream({ ...PDF_ANSWER, text: "<b id='x'>hi</b> [click](https://evil.example) ![p](https://evil.example/p.png)", sources: [] });
  const { container } = await openDemo();
  await ask("How?");
  expect(await screen.findByText(/click/)).toBeTruthy();
  expect(container.querySelector("#x, img, a[href*=evil]")).toBeNull();
});

function hold(...events) {
  // A reply that has not finished yet
  const text = events.map((e) => JSON.stringify(e) + "\n").join("");
  return () => new Response(new ReadableStream({ start: (c) => c.enqueue(new TextEncoder().encode(text)) }));
}

const SEARCH = { type: "tool", tool: "search_pdf", argument: "rename remote" };

test("shows each step of the work while the visitor waits", async () => {
  replies["/ask"] = hold(
    SEARCH,
    { type: "found", tool: "search_pdf", places: ["54", "55"] },
    { type: "tool", tool: "web_lookup", argument: "git rename" },
    { type: "found", tool: "web_lookup", places: ["a.example"] },
  );
  await openDemo();
  await ask("How?");
  await screen.findByText("Reading a.example");
  expect(screen.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
    "Reading your question",
    "Searching Pro Git for “rename remote”",
    "Reading pages 54 and 55",
    "Not enough there. Searching the web for “git rename”",
    "Reading a.example",
  ]);
});

test.each([
  ["a second search", [SEARCH, { type: "found", tool: "search_pdf", places: ["9"] }, SEARCH], "Looking again, for “rename remote”"],
  ["one page", [SEARCH, { type: "found", tool: "search_pdf", places: ["9"] }], "Reading page 9"],
  ["nothing new", [SEARCH, { type: "found", tool: "search_pdf", places: [] }], "Nothing new there. Deciding what to do next"],
  ["a web search alone", [{ ...SEARCH, tool: "web_lookup" }], "Searching the web for “rename remote”"],
  ["a sum", [{ type: "tool", tool: "calculator", argument: "2 * 3" }], "Working out 2 * 3"],
  ["a finished sum", [{ type: "found", tool: "calculator", places: [] }], "Writing the answer"],
])("explains %s", async (_, steps, words) => {
  replies["/ask"] = hold(...steps);
  await openDemo();
  await ask("How?");
  expect(await screen.findByText(words)).toBeTruthy();
});

test("counts down while waiting for the limit", async () => {
  replies["/ask"] = hold({ type: "waiting", seconds: 12 });
  await openDemo();
  await ask("How?");
  expect(await screen.findByText(/This continues in 12 seconds/)).toBeTruthy();
  expect(await screen.findByText(/This continues in 11 seconds/, {}, { timeout: 2500 })).toBeTruthy();
});

test.each([
  ["a limit", () => stream({ type: "limit", message: "Today's free limit is used up.", daily: true }), /limit is used up/],
  ["a refusal", () => refuse(404, "Your PDF is no longer in memory."), /no longer in memory/],
  ["a refusal without a plain message", () => refuse(422, [{ msg: "raw" }]), /Something went wrong/],
  ["no connection", () => { throw new TypeError("Failed to fetch"); }, /Could not reach the server/],
  ["a reply that stops half way", () => stream({ type: "waiting", seconds: 1 }), /connection was lost/],
])("%s is explained and the question is kept", async (_, reply, message) => {
  replies["/ask"] = reply;
  await openDemo();
  await ask("How?");
  expect(await screen.findByText(message)).toBeTruthy();
  expect(screen.getByLabelText("Your question").value).toBe("How?");
});

test("a sample question replays its saved steps, then its answer, without calling the API", async () => {
  await openDemo();
  await userEvent.click(screen.getByRole("button", { name: examples[1].question }));
  expect(await screen.findByText(/^Searching Pro Git for/)).toBeTruthy();
  expect(screen.queryByText("Saved run")).toBeNull();
  expect(await screen.findByText("Saved run", {}, { timeout: 4000 })).toBeTruthy();
  expect(sent).toEqual([]);
});

test("a sum shows how it was worked out", async () => {
  replies["/ask"] = () => stream({ ...PDF_ANSWER, text: "372", tools: ["calculator"], sources: [] });
  await openDemo();
  await ask("15% of 2480?");
  expect(await screen.findByText("Worked out with the calculator")).toBeTruthy();
});

test("a PDF dropped anywhere is read, and its progress shown", async () => {
  replies["/documents"] = hold({ type: "reading", done: 1, total: 4 });
  render(<App />);
  fireEvent.drop(window, { dataTransfer: { files: [new File(["x"], "notes.pdf")] } });
  expect(await screen.findByText("25%")).toBeTruthy();
  expect(screen.getByText("Reading notes.pdf")).toBeTruthy();
});

test("a new PDF clears the chat and is used for the next question", async () => {
  replies["/documents"] = () => stream({ type: "reading", done: 1, total: 2 }, { type: "ready", document_id: "abc", pages: 2 });
  await openDemo();
  await ask("How?");
  await findAnswer();
  await upload();
  expect(await screen.findByText(/notes\.pdf/)).toBeTruthy();
  await screen.findByLabelText("Your question");
  expect(screen.queryByRole("button", { name: "Page 54" })).toBeNull();
  await ask("What?");
  await findAnswer();
  expect(JSON.parse(sent.at(-1).body)).toMatchObject({ history: [], document_id: "abc" });
});

test("a PDF over 10 MB is refused before it is sent", async () => {
  render(<App />);
  const file = new File(["x"], "big.pdf", { type: "application/pdf" });
  Object.defineProperty(file, "size", { value: 10 * 1024 * 1024 + 1 });
  await userEvent.upload(screen.getByLabelText("Upload a PDF"), file);
  expect((await screen.findByRole("alert")).textContent).toMatch(/larger than 10 MB/);
  expect(sent).toEqual([]);
});

test("a refused PDF is explained and the chat stays", async () => {
  replies["/documents"] = () => stream({ type: "error", message: "This PDF looks scanned" });
  await openDemo();
  await ask("How?");
  await findAnswer();
  await upload();
  expect(await screen.findByText(/looks scanned/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Page 54" })).toBeTruthy();
  expect(screen.getByLabelText("Your question").placeholder).toBe("Ask a follow-up");
});

test("the tenth question is the last, and a new chat starts again", async () => {
  await openDemo();
  for (let n = 1; n <= 10; n++) {
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: `q${n}` } });
    fireEvent.submit(screen.getByLabelText("Your question"));
    await waitFor(() => expect(screen.getAllByRole("button", { name: "Page 54" })).toHaveLength(n));
  }
  expect(screen.getByLabelText("Your question").disabled).toBe(true);
  await userEvent.click(screen.getByRole("button", { name: "Start a new chat" }));
  expect(screen.getByLabelText("Your question").disabled).toBe(false);
  expect(screen.queryByRole("button", { name: "Page 54" })).toBeNull();
});

test("a slow connection is not called a sleeping server", async () => {
  replies["/health"] = () => new Promise((reply) => setTimeout(() => reply(new Response("{}")), 2500));
  await openDemo();
  await new Promise((next) => setTimeout(next, 2000));
  expect(screen.queryByText(/server is waking up/)).toBeNull();
});

test("a check that gets stuck is tried again, and the question is still answered", async () => {
  await openDemo();
  let stuck = 1;
  replies["/health"] = ({ signal }) =>
    stuck-- > 0
      ? new Promise((_, fail) => signal.addEventListener("abort", () => fail(signal.reason)))
      : new Response("{}");
  await ask("How?");
  expect(await screen.findByText(/slow to answer/, {}, { timeout: 6000 })).toBeTruthy();
  expect(await screen.findByRole("button", { name: "Page 54" }, { timeout: 3500 })).toBeTruthy();
}, 12000);

test("a page that gave two passages is named once", async () => {
  const [source] = PDF_ANSWER.sources;
  replies["/ask"] = () => stream({ ...PDF_ANSWER, text: "Rename it [1][2].", sources: [source, { ...source, number: 2, text: "More." }] });
  await openDemo();
  await ask("How?");
  await findAnswer(); // fails when there are two
  expect(screen.getByRole("button", { name: "Source 2" })).toBeTruthy();
});

test("says so when the server is waking up", async () => {
  replies["/health"] = () => refuse(502, "asleep");
  await openDemo();
  expect(await screen.findByText(/server is waking up/, {}, { timeout: 3000 })).toBeTruthy();
});

test("a question asked while the server sleeps wakes it first, then is answered", async () => {
  await openDemo();
  let refusals = 1;
  replies["/health"] = () => (refusals-- > 0 ? refuse(502, "asleep") : new Response("{}"));
  await ask("How?");
  expect(sent).toEqual([]);
  expect(await screen.findByText(/server is waking up/, {}, { timeout: 2500 })).toBeTruthy();
  expect(await screen.findByRole("button", { name: "Page 54" }, { timeout: 3500 })).toBeTruthy();
  expect(sent).toHaveLength(1);
}, 10000);

test("being offline is said at once", async () => {
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
  replies["/health"] = () => { throw new TypeError("Failed to fetch"); };
  await openDemo();
  await ask("How?");
  expect(await screen.findByText(/Could not reach the server/)).toBeTruthy();
  vi.restoreAllMocks();
});

test("the light follows the cursor", () => {
  render(<App />);
  // jsdom has no PointerEvent coordinates, a mouse event of the same name carries them
  window.dispatchEvent(new MouseEvent("pointermove", { clientX: 40, clientY: 70 }));
  expect(document.documentElement.style.getPropertyValue("--x")).toBe("40px");
  expect(document.documentElement.style.getPropertyValue("--y")).toBe("70px");
});

test("a refresh brings the chat back", async () => {
  const { unmount } = await openDemo();
  await ask("How do I rename a remote?");
  await findAnswer();
  await waitFor(() => expect(localStorage["docrecall-chat"]).toContain("asked"));
  unmount();
  render(<App />);
  expect(screen.queryByText(/Ask your PDF/)).toBeNull();
  await findAnswer();
  expect(screen.getByRole("heading", { name: "How do I rename a remote?" })).toBeTruthy();
  await ask("And then?");
  await waitFor(() => expect(JSON.parse(sent[1].body).history).toHaveLength(1));
});

test("a chat that was deleted after 7 days is explained", async () => {
  localStorage["docrecall-chat"] = JSON.stringify({ id: "x", doc: { id: null, title: "Pro Git", pages: 501 }, asked: true });
  render(<App />);
  expect((await screen.findByRole("alert")).textContent).toMatch(/7 days/);
  expect(screen.getByText(/Ask your PDF/)).toBeTruthy();
  expect(localStorage["docrecall-chat"]).toBeUndefined();
});

test("an answer that could not be saved is still shown", async () => {
  replies["/chat"] = () => new Response("", { status: 500 });
  await openDemo();
  await ask("How?");
  await findAnswer();
  expect((await screen.findByRole("alert")).textContent).toMatch(/could not be saved/);
});

test("going home forgets the chat", async () => {
  await openDemo();
  await userEvent.click(screen.getByRole("button", { name: "DocRecall" }));
  expect(localStorage["docrecall-chat"]).toBeUndefined();
});
