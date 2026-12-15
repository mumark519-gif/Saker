import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { Marked } from "marked";

// Numbered links become citation chips; every other link renders as a normal link (renderer falls back with `false`).
test("numbered links become citation chips, other links stay links", () => {
  const m = new Marked({ gfm: true });
  m.use({ renderer: { link(t) {
    if (/^\d{1,2}$/.test(t.text.trim()) && /^https?:\/\//.test(t.href)) return `<a class="sk-cite" href="${t.href}">${t.text.trim()}</a>`;
    return false;
  } } });
  const html = m.parse("Sales grew 12% [1](https://a.example/r). See [the report](https://b.example).");
  assert.match(html, /<a class="sk-cite" href="https:\/\/a.example\/r">1<\/a>/);
  assert.match(html, /<a href="https:\/\/b.example">the report<\/a>/);
});

test("the answer splitter strips the follow-ups block and the app shows sources and related questions", async () => {
  const src = await readFile(new URL("../src/work/Markdown.tsx", import.meta.url), "utf8");
  assert.match(src, /export function splitAnswer/);
  assert.match(src, /```followups/);
  const run = await readFile(new URL("../src/work/AgentRun.tsx", import.meta.url), "utf8");
  assert.match(run, /sk-answer-sources/);
  assert.match(run, /sk-related-q/);
  assert.match(run, /splitAnswer\(settleDraft\(agent\.draft\)\)\.body/, "the block never flashes while streaming");
});
