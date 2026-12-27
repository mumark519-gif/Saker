import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const { careRunText, nextTime } = await import("../src/work/careRun.ts");

// Saker Care: a look for ideas that broke off says so, and says when it runs again.
const now = new Date(2026, 11, 28, 9, 0);
const at = (days, hours, minutes = 0) => new Date(2026, 11, 28 + days, hours, minutes).toISOString();

test("the next try is said in plain words", () => {
  assert.match(nextTime(at(0, 14, 30), now), /^at /);
  assert.match(nextTime(at(1, 9), now), /^tomorrow at /);
  assert.match(nextTime(at(5, 9), now), /^on /);
  assert.equal(nextTime(at(0, 8), now), "in a moment");
  assert.equal(nextTime(null, now), "soon");
});

test("each way a look for ideas can break off has its own line", () => {
  const run = (state) => ({ state, job_id: "j1", ended_at: null, next_at: at(0, 10), });
  assert.match(careRunText(run("retrying"), now), /didn't finish\. Saker tries again at /);
  assert.match(careRunText(run("limited"), now), /usage limit paused .* picks up again at /);
  assert.match(careRunText(run("gave_up"), now), /after a few tries\. Saker looks again at /);
  assert.equal(careRunText(null, now), null);
});

test("both Care views show the note", async () => {
  for (const file of ["CarePanel.tsx", "CareHome.tsx"]) {
    const source = await readFile(new URL(`../src/work/${file}`, import.meta.url), "utf8");
    assert.match(source, /<CareRunNote run=\{g\.last_run\} \/>/);
  }
});
