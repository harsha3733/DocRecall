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
let sent; // every request except /health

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
  sent = [];
  replies = { "/health": () => new Response("{}"), "/ask": () => stream(PDF_ANSWER) };
  vi.stubGlobal("fetch", async (url, options) => {
    const path = new URL(url).pathname;
    if (path !== "/health") sent.push({ path, body: options.body });
    return replies[path]();
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function ask(question) {
  await userEvent.type(screen.getByLabelText("Your question"), question + "{Enter}");
}

async function upload(name = "notes.pdf") {
  await userEvent.upload(screen.getByLabelText("Upload your own PDF"), new File(["x"], name, { type: "application/pdf" }));
}

test("shows the answer, the tool used and the page it came from", async () => {
  render(<App />);
  await ask("How do I rename a remote?");
  expect(await screen.findByText("git remote rename")).toBeTruthy();
  expect(screen.getByText("Searched the PDF")).toBeTruthy();
  expect(screen.getByText("Page 54")).toBeTruthy();
  expect(screen.getByText("Use git remote rename here.", { selector: "mark" })).toBeTruthy();
});

test("a citation opens its source", async () => {
  render(<App />);
  await ask("How?");
  await userEvent.click(await screen.findByRole("button", { name: "Source 1" }));
  expect(screen.getByText("Page 54").closest("details").open).toBe(true);
});

test("a follow-up sends the chat so far", async () => {
  render(<App />);
  await ask("First?");
  await screen.findByText("Page 54");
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
    stream({ ...PDF_ANSWER, text: "Yes [1].", tools: ["search_pdf", "web_lookup"], sources: [web(1, "Good", "https://a.example/x"), web(2, "**Bad**", "javascript:alert(1)")] });
  render(<App />);
  await ask("How?");
  expect((await screen.findByRole("link", { name: /Good/ })).href).toBe("https://a.example/x");
  expect(screen.queryByRole("link", { name: /Bad/ })).toBeNull();
  expect(screen.getByText("**Bad**")).toBeTruthy();
  expect(screen.getByText("Searched the PDF, then the web")).toBeTruthy();
});

test("HTML, links and pictures written by the model do not work", async () => {
  replies["/ask"] = () =>
    stream({ ...PDF_ANSWER, text: "<b id='x'>hi</b> [click](https://evil.example) ![p](https://evil.example/p.png)", sources: [] });
  const { container } = render(<App />);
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
  render(<App />);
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
  render(<App />);
  await ask("How?");
  expect(await screen.findByText(words)).toBeTruthy();
});

test("counts down while waiting for the limit", async () => {
  replies["/ask"] = hold({ type: "waiting", seconds: 12 });
  render(<App />);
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
  render(<App />);
  await ask("How?");
  expect(await screen.findByText(message)).toBeTruthy();
  expect(screen.getByLabelText("Your question").value).toBe("How?");
});

test("a saved example answers without calling the API", async () => {
  render(<App />);
  await userEvent.click(screen.getByRole("button", { name: examples[0].question }));
  expect(await screen.findByText("Saved answer")).toBeTruthy();
  expect(sent).toEqual([]);
});

test("a new PDF clears the chat and is used for the next question", async () => {
  replies["/documents"] = () => stream({ type: "reading", done: 1, total: 2 }, { type: "ready", document_id: "abc", pages: 2 });
  render(<App />);
  await ask("How?");
  await screen.findByText("Page 54");
  await upload();
  expect(await screen.findByText("notes.pdf")).toBeTruthy();
  expect(screen.queryByText("Page 54")).toBeNull();
  await ask("What?");
  await screen.findByText("Page 54");
  expect(JSON.parse(sent.at(-1).body)).toMatchObject({ history: [], document_id: "abc" });
});

test("a refused PDF is explained and the chat stays", async () => {
  replies["/documents"] = () => stream({ type: "error", message: "This PDF looks scanned" });
  render(<App />);
  await ask("How?");
  await screen.findByText("Page 54");
  await upload();
  expect(await screen.findByText(/looks scanned/)).toBeTruthy();
  expect(screen.getByText("Page 54")).toBeTruthy();
  expect(screen.getByText("Pro Git", { selector: "strong" })).toBeTruthy();
});

test("the tenth question is the last, and a new chat starts again", async () => {
  render(<App />);
  for (let n = 1; n <= 10; n++) {
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: `q${n}` } });
    fireEvent.submit(screen.getByLabelText("Your question"));
    await waitFor(() => expect(screen.getAllByText("Page 54")).toHaveLength(n));
  }
  expect(screen.getByLabelText("Your question").disabled).toBe(true);
  await userEvent.click(within(screen.getByRole("main")).getByRole("button", { name: "Start a new chat" }));
  expect(screen.getByLabelText("Your question").disabled).toBe(false);
  expect(screen.queryByText("Page 54")).toBeNull();
});

test("says so when the server is waking up", async () => {
  replies["/health"] = () => new Promise(() => {});
  render(<App />);
  expect(await screen.findByText(/server is waking up/, {}, { timeout: 3000 })).toBeTruthy();
});

test("a question asked while the server sleeps wakes it first, then is answered", async () => {
  render(<App />);
  let refusals = 1;
  replies["/health"] = () => (refusals-- > 0 ? refuse(502, "asleep") : new Response("{}"));
  await ask("How?");
  expect(sent).toEqual([]);
  expect(await screen.findByText(/Waking it up/, {}, { timeout: 2500 })).toBeTruthy();
  expect(await screen.findByText("Page 54", {}, { timeout: 3500 })).toBeTruthy();
  expect(sent).toHaveLength(1);
}, 10000);

test("being offline is said at once", async () => {
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
  replies["/health"] = () => { throw new TypeError("Failed to fetch"); };
  render(<App />);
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
