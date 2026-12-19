// Small pure helpers for the worker (kept apart so they can be tested without Chrome).

const STOP = new Set(["the", "a", "an", "to", "of", "and", "or", "in", "on", "for", "with", "my", "this", "that", "button", "link", "field", "box"]);

/** Words worth matching in a find query. */
export function words(query) {
  return String(query || "").toLowerCase().split(/[^\p{L}\p{N}]+/u).filter((w) => w && !STOP.has(w));
}

/**
 * Find what matches a query on a read page: the controls (with refs) and lines of text, best first.
 * `items` are the "[n] kind: label (state)" lines; `text` is the page text.
 */
export function findIn({ items = [], text = "" }, query, limit = 20) {
  const want = words(query);
  const phrase = String(query || "").toLowerCase().trim();
  if (!want.length && !phrase) return { items: [], lines: [] };
  const score = (line) => {
    const low = line.toLowerCase();
    let s = phrase && low.includes(phrase) ? 5 : 0;
    for (const w of want) if (low.includes(w)) s += 1;
    return want.length ? (s >= Math.max(1, Math.ceil(want.length / 2)) ? s : 0) : s;
  };
  const rank = (list) => list.map((line, i) => ({ line, i, s: score(line) })).filter((x) => x.s > 0)
    .sort((a, b) => b.s - a.s || a.i - b.i).slice(0, limit).map((x) => x.line);
  const textLines = String(text).split("\n").map((l) => l.trim()).filter((l) => l && l.length < 400);
  return { items: rank(items), lines: rank(textLines).slice(0, 10) };
}

export function describeFind(found, query) {
  if (!found.items.length && !found.lines.length) return `Nothing on this page matches "${query}". Scroll, or read the whole page.`;
  const parts = [];
  if (found.items.length) parts.push(`Matching things you can use:\n${found.items.join("\n")}`);
  if (found.lines.length) parts.push(`Matching text:\n${found.lines.map((l) => `- ${l}`).join("\n")}`);
  return parts.join("\n\n");
}

/** A short, plain label for the page's "Saker is working" bar. */
export function stepLabel(step) {
  const a = step?.action;
  return ({
    open: "opening a page", navigate: "going to a page", read: "reading the page", find: `looking for "${String(step?.query || "").slice(0, 40)}"`,
    page_text: "reading the page", click: "clicking", type: "typing", key: `pressing ${String(step?.keys || "").slice(0, 20)}`, hover: "pointing at something",
    select: "choosing an option", scroll: "scrolling", wait: "waiting for the page", screenshot: "looking at the page", back: "going back",
    forward: "going forward", console: "checking for errors", network: "checking requests", batch: "working through steps",
  })[a] || "working on this page";
}
