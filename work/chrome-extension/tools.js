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

// Frames that only hold adverts or tracking: never worth reading.
const ADS = /doubleclick\.|googlesyndication\.|adservice\.|amazon-adsystem\.|adnxs\.|taboola\.|outbrain\.|criteo\.|moatads\.|pubmatic\.|rubiconproject\./i;

/** An embedded part's refs: its number times 1000, plus the ref inside it. The page's own refs stay under 1000. */
export const FRAME_STEP = 1000;
export const splitRef = (ref) => (ref >= FRAME_STEP ? { part: Math.floor(ref / FRAME_STEP), local: ref % FRAME_STEP } : { part: 0, local: ref });

/**
 * Which embedded parts to read, with their numbers. A frame keeps its number while the tab lives, so a ref from an
 * earlier read never points into a different frame. `known` is { frameId: number }.
 */
export function numberFrames(found, known = {}, most = 6) {
  const numbers = { ...known };
  const parts = [];
  for (const { frameId, result } of found) {
    if (!result || parts.length >= most || ADS.test(result.url)) continue;
    numbers[frameId] ||= Math.max(0, ...Object.values(numbers)) + 1;
    let site = ""; try { site = new URL(result.url).hostname.replace(/^www\./, ""); } catch { /* no address */ }
    parts.push({ frameId, part: numbers[frameId], site: site || "this page" });
  }
  return { numbers, parts };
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

// ---------------------------------------------------------------- steps that wait for the person's OK

const COMMIT = /(?<![\p{L}])(publish|post|tweet|share|send|submit|pay|buy|purchase|place (?:your )?order|order now|book|reserve|subscribe|donate|transfer|withdraw|delete|remove|confirm|schedule|sign up|create account|unsubscribe|cancel (?:subscription|order|booking|plan)|close account|deactivate|accept|apply now|bid)(?![\p{L}])/iu;
const COMMIT_LINK = /(?<![\p{L}])(delete|remove|unsubscribe|confirm|place (?:your )?order|pay now|cancel (?:subscription|order|booking|plan)|close account|deactivate)(?![\p{L}])/iu;

/** The kind of step that can send, buy, delete or submit something, so it's worth looking at what it acts on. */
export function canCommit(step) {
  if (step?.action === "click") return true;
  if (step?.action === "type") return !!step.submit;
  return step?.action === "key" && /(^|\+)\s*(enter|return|space|delete|backspace)\s*$/i.test(String(step.keys || ""));
}

/**
 * What the person is asked to approve before this step, or "" when it's harmless. `target` is what page.js
 * describeTarget found; `url` is the page it's on. Search boxes, cookie notices and plain links don't ask.
 */
export function commitLabel(step, target, url, inside = "") {
  if (!canCommit(step) || !target || target.kind === "gone") return "";
  let site = ""; try { site = new URL(url).hostname.replace(/^www\./, ""); } catch { /* no address */ }
  const on = `${site ? ` on ${site}` : ""}${inside ? ` (inside ${inside})` : ""}`;
  const key = step.action === "key" ? String(step.keys).split("+").pop().trim().toLowerCase() : "";
  if (key === "delete" || key === "backspace") return target.kind === "field" ? "" : `Press ${key === "delete" ? "Delete" : "Backspace"}${on}`;
  if (target.kind === "frame") return ""; // another site's frame can't be used this way: the step says to use its refs
  if (target.kind === "field") {
    if (step.action === "click" || key === "space" || target.search) return "";
    if (key && target.choosing && !String(step.keys).includes("+")) return ""; // picks a suggestion
    return `Submit what's typed${on}`;
  }
  if (target.kind === "none" || (key && target.kind === "other") || target.consent) return "";
  const name = target.name.length <= 80 ? target.name : "";
  const commits = target.kind === "link" ? COMMIT_LINK.test(name) : (target.submit && !target.search) || (target.kind === "button" && COMMIT.test(name));
  return commits ? `Click "${(name || "Submit").slice(0, 60)}"${on}` : "";
}

/** Chrome's own words for pages an extension can't read, in words that help. Null for any other error. */
export function unreadable(message) {
  if (/showing error page/i.test(message)) return "This page didn't load. Check the address, or try again in a moment.";
  if (/cannot access|cannot be scripted|extensions gallery|cannot be edited/i.test(message)) {
    return "This page can't be read from the extension (a PDF, a Chrome page or the Web Store). Try screenshot to look at it.";
  }
  return null;
}
