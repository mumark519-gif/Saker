import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

// A tiny localStorage for Node, so the real helpers run as they do in the browser.
class Memory {
  constructor() { this.map = new Map(); }
  get length() { return this.map.size; }
  key(i) { return [...this.map.keys()][i] ?? null; }
  getItem(k) { return this.map.has(k) ? this.map.get(k) : null; }
  setItem(k, v) { this.map.set(k, String(v)); }
  removeItem(k) { this.map.delete(k); }
  clear() { this.map.clear(); }
}
globalThis.localStorage = new Memory();
const { draftKey, loadDraft, saveDraft, clearDraft, DRAFT_MAX_AGE_MS, DRAFT_MAX_KEPT, DRAFT_MAX_CHARS } = await import("../src/work/drafts.ts");

test("a draft is kept per conversation and for the new-task box", () => {
  localStorage.clear();
  assert.equal(draftKey(), "home");
  assert.equal(draftKey("abc"), "run:abc");
  saveDraft(draftKey(), "Plan a trip to Lahore");
  saveDraft(draftKey("abc"), "And add a day in Murree");
  assert.equal(loadDraft("home"), "Plan a trip to Lahore");
  assert.equal(loadDraft("run:abc"), "And add a day in Murree");
  assert.equal(loadDraft("run:other"), "");
});

test("blank text or clearing forgets the draft", () => {
  localStorage.clear();
  saveDraft("home", "something");
  saveDraft("home", "   \n ");
  assert.equal(loadDraft("home"), "");
  saveDraft("run:x", "keep me");
  clearDraft("run:x");
  assert.equal(loadDraft("run:x"), "");
});

test("drafts older than two weeks are dropped", () => {
  localStorage.clear();
  const then = 1_000_000;
  saveDraft("home", "old idea", then);
  assert.equal(loadDraft("home", then + DRAFT_MAX_AGE_MS - 1), "old idea");
  assert.equal(loadDraft("home", then + DRAFT_MAX_AGE_MS + 1), "");
  assert.equal(localStorage.length, 0);
});

test("only the newest drafts are kept, and very long text is capped", () => {
  localStorage.clear();
  for (let i = 0; i < DRAFT_MAX_KEPT + 5; i += 1) saveDraft(`run:${i}`, `draft ${i}`, 1_000 + i);
  assert.equal(localStorage.length, DRAFT_MAX_KEPT);
  assert.equal(loadDraft("run:0", 2_000), "");
  assert.equal(loadDraft(`run:${DRAFT_MAX_KEPT + 4}`, 2_000), `draft ${DRAFT_MAX_KEPT + 4}`);
  saveDraft("home", "x".repeat(DRAFT_MAX_CHARS + 50));
  assert.equal(loadDraft("home").length, DRAFT_MAX_CHARS);
});

test("broken or blocked storage never breaks typing", () => {
  localStorage.clear();
  localStorage.setItem("saker_draft:home", "{not json");
  assert.equal(loadDraft("home"), "");
  const real = globalThis.localStorage;
  globalThis.localStorage = { ...real, getItem() { throw new Error("blocked"); }, setItem() { throw new Error("full"); },
    removeItem() { throw new Error("blocked"); }, key() { return null; }, length: 0 };
  assert.doesNotThrow(() => saveDraft("home", "text"));
  assert.equal(loadDraft("home"), "");
  globalThis.localStorage = real;
});

test("the message bars keep drafts, give back failed sends, and show what's queued", async () => {
  const run = await readFile(new URL("../src/work/AgentRun.tsx", import.meta.url), "utf8");
  const home = await readFile(new URL("../src/work/Home.tsx", import.meta.url), "utf8");
  const composer = await readFile(new URL("../src/work/Composer.tsx", import.meta.url), "utf8");
  // Drafts: per chat, never for private chats.
  assert.match(run, /useDraft\(draftKey\(jobId\), keepDraft\)/);
  assert.match(home, /useDraft\(draftKey\(\), !incognito/);
  // A reply that fails comes back into the box; the bar keeps its files.
  assert.match(run, /if \(!ok\) setReturned\(text\)/);
  assert.match(composer, /ok === false\) \{ putBack\(sent\)/);
  // A queued message keeps its files, style and Research, belongs to its own chat, and can be edited or removed.
  assert.match(run, /queued\.jobId !== job\.id/);
  assert.match(run, /documentIds: next\.attachments/);
  assert.match(run, /<QueuedMessage /);
});

test("Saker Code keeps drafts with the very same helper", async () => {
  const work = await readFile(new URL("../src/work/drafts.ts", import.meta.url), "utf8");
  const code = await readFile(new URL("../../../code/apps/web/src/lib/drafts.ts", import.meta.url), "utf8");
  assert.equal(code, work, "code/apps/web/src/lib/drafts.ts must stay identical to work/frontend/src/work/drafts.ts");
  for (const page of ["pages/app/AppChat.tsx", "pages/AgentWorkspace.tsx", "ide/AgentPane.tsx"]) {
    const src = await readFile(new URL(`../../../code/apps/web/src/${page}`, import.meta.url), "utf8");
    assert.match(src, /useDraft\(/, `${page} keeps what you type`);
    assert.match(src, /back in the box/, `${page} gives back a message that didn't send`);
  }
});
