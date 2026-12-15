import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

// Today (like Claude Duet's home) is reachable, counts what needs you, and turns on the ready-made morning brief.
test("Today page is wired into the sidebar and uses the morning brief routine", async () => {
  const app = await readFile(new URL("../src/work/WorkApp.tsx", import.meta.url), "utf8");
  assert.match(app, /route: "today", path: "#\/today"/);
  assert.match(app, /first === "today"/);
  assert.match(app, /WAITING_ON_YOU\.has\(j\.status\)/);
  const today = await readFile(new URL("../src/work/Today.tsx", import.meta.url), "utf8");
  assert.match(today, /READY\[0\]/);
  assert.match(today, /createRoutine\(project\.id, BRIEF\.title, BRIEF\.objective, briefCron\(time\)\)/);
  const routines = await readFile(new URL("../src/work/Routines.tsx", import.meta.url), "utf8");
  assert.match(routines, /export const READY = \[\s*\{ title: "Morning brief"/);
});
