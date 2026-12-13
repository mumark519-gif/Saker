import { test } from "node:test";
import assert from "node:assert/strict";
import { nextRun } from "../schedule.js";

const at = (s) => new Date(s);

test("daily runs later today, or tomorrow once the time has passed", () => {
  assert.equal(new Date(nextRun({ freq: "daily", time: "09:00" }, at("2026-12-14T08:00:00"))).toString(), at("2026-12-14T09:00:00").toString());
  assert.equal(new Date(nextRun({ freq: "daily", time: "09:00" }, at("2026-12-14T09:00:00"))).toString(), at("2026-12-15T09:00:00").toString());
});

test("weekdays skip Saturday and Sunday", () => {
  // Friday evening → Monday morning.
  assert.equal(new Date(nextRun({ freq: "weekdays", time: "08:30" }, at("2026-12-18T20:00:00"))).toString(), at("2026-12-21T08:30:00").toString());
});

test("weekly runs on the chosen day", () => {
  // Monday → the coming Thursday (day 4).
  assert.equal(new Date(nextRun({ freq: "weekly", day: 4, time: "17:00" }, at("2026-12-14T10:00:00"))).toString(), at("2026-12-17T17:00:00").toString());
  // Same day, after the time → next week.
  assert.equal(new Date(nextRun({ freq: "weekly", day: 1, time: "09:00" }, at("2026-12-14T10:00:00"))).toString(), at("2026-12-21T09:00:00").toString());
});
