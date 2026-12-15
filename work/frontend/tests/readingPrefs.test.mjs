import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

// Chat font and text size work the same in both apps: one helper, copied, and applied at start-up.
test("reading preferences are identical in Saker Work and Saker Code and applied on start", async () => {
  const work = await readFile(new URL("../src/work/readingPrefs.ts", import.meta.url), "utf8");
  const code = await readFile(new URL("../../../code/apps/web/src/lib/readingPrefs.ts", import.meta.url), "utf8");
  assert.equal(work, code);
  assert.match(await readFile(new URL("../src/main.tsx", import.meta.url), "utf8"), /applyReadingPrefs\(\);/);
  assert.match(await readFile(new URL("../../../code/apps/web/src/main.tsx", import.meta.url), "utf8"), /applyReadingPrefs\(\);/);
  const css = await readFile(new URL("../src/work/conversation.css", import.meta.url), "utf8");
  assert.match(css, /data-chat-font="serif"/);
  assert.match(css, /data-text-size="large"/);
});
