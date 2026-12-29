// Which chat this browser had open: { id, doc, asked }. The chat itself is on the server.
// A browser may refuse storage. Then a refresh starts over, and everything else still works.

const KEY = "docrecall-chat";

export function remember(chat) {
  try {
    if (chat) localStorage.setItem(KEY, JSON.stringify(chat));
    else localStorage.removeItem(KEY);
  } catch {
    // see above
  }
}

export function recall() {
  try {
    return JSON.parse(localStorage.getItem(KEY));
  } catch {
    return null;
  }
}
