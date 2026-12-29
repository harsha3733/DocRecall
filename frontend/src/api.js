// Talks to docrecall/api.py. Long replies arrive as events: lines of JSON, sent as they happen.

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";
const FINAL_EVENTS = ["answer", "ready"];
const UNREACHABLE = "Could not reach the server. Check your connection and try again.";
const WAKING = "The free server is waking up. This can take up to a minute.";
const SLOW = "The server is slow to answer. Still trying.";
const RETRY_AFTER = 2000;
const GIVE_UP_AFTER = 120_000;
const CHECK_TIMEOUT = 5000;

/** What /health says: { health }, or { refused }. A check stuck on a bad connection is given up, and was not refused. */
async function checkHealth() {
  try {
    const response = await fetch(`${API_URL}/health`, { signal: AbortSignal.timeout(CHECK_TIMEOUT) });
    return response.ok ? { health: await response.json() } : { refused: true };
  } catch (error) {
    return { refused: error.name !== "TimeoutError" };
  }
}

/**
 * Waits until the API answers, and returns what /health says. Nothing may be sent before this returns, because the free
 * server sleeps after 15 quiet minutes and takes up to a minute to wake. It refuses the first requests and keeps later
 * ones waiting. Calls onDelay with what to tell the visitor: only a refusal proves that the server was asleep.
 */
export async function wakeUp(onDelay) {
  const started = Date.now();
  let told = "";
  while (true) {
    const { health, refused } = await checkHealth();
    if (health) return health;
    if (!navigator.onLine || Date.now() - started > GIVE_UP_AFTER) throw new Error(UNREACHABLE);
    const message = refused || told === WAKING ? WAKING : SLOW;
    if (message !== told) onDelay(message);
    told = message;
    await new Promise((next) => setTimeout(next, RETRY_AFTER));
  }
}

/** Sends the request, calls onProgress for each event on the way, and returns the last event. */
async function lastEvent(path, options, onProgress) {
  await wakeUp((message) => onProgress({ type: "delay", message }));
  let response;
  try {
    response = await fetch(API_URL + path, { method: "POST", ...options });
  } catch {
    throw new Error(UNREACHABLE);
  }
  if (!response.ok) {
    const { detail } = await response.json().catch(() => ({}));
    throw new Error(typeof detail === "string" ? detail : "Something went wrong. Please try again.");
  }

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let text = "";
  while (true) {
    const { done, value } = await reader.read().catch(() => ({ done: true }));
    if (done) throw new Error("The connection was lost. Please try again.");
    const lines = (text + value).split("\n");
    text = lines.pop(); // the last piece may be half a line
    for (const event of lines.map((line) => JSON.parse(line))) {
      if (event.type === "limit" || event.type === "error") throw new Error(event.message);
      if (FINAL_EVENTS.includes(event.type)) return event;
      onProgress(event);
    }
  }
}

export function askQuestion(question, history, documentId, onProgress) {
  const body = JSON.stringify({ question, history, document_id: documentId });
  return lastEvent("/ask", { body, headers: { "Content-Type": "application/json" } }, onProgress);
}

export function uploadPdf(file, onProgress) {
  return lastEvent("/documents", { body: file, headers: { "Content-Type": "application/pdf" } }, onProgress);
}

/** The chat's exchanges, or null when the server no longer has it. */
export async function loadChat(chat) {
  await wakeUp(() => {}); // the page shows the delay already, see useServer in App.jsx
  const response = await fetch(`${API_URL}/chat`, { headers: { "Chat-Id": chat.id } }).catch(() => null);
  if (!response?.ok) throw new Error("Your last chat could not be opened. Refresh the page to try again.");
  return (await response.json()).exchanges;
}

export async function saveChat(chat, exchanges) {
  await wakeUp(() => {});
  const body = JSON.stringify({ exchanges, document_id: chat.doc.id });
  const headers = { "Chat-Id": chat.id, "Content-Type": "application/json" };
  const response = await fetch(`${API_URL}/chat`, { method: "PUT", body, headers });
  if (!response.ok) throw new Error("Not saved");
}
