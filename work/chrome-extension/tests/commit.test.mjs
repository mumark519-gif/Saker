import assert from "node:assert/strict";
import test from "node:test";
import { canCommit, commitLabel, numberFrames, splitRef, unreadable } from "../tools.js";

const url = "https://www.shop.example/cart";
const button = (name, more = {}) => ({ kind: "button", name, ...more });
const click = (target) => commitLabel({ action: "click", ref: 1 }, target, url);

test("clicks that send, buy, delete or submit ask first", () => {
  assert.equal(click(button("Send ‪(Ctrl-Enter)‬")), 'Click "Send ‪(Ctrl-Enter)‬" on shop.example');
  for (const name of ["Post", "Buy now", "Place your order", "Delete", "Confirm booking", "Unsubscribe"]) assert.ok(click(button(name)), name);
  assert.ok(click(button("Weiter", { submit: true })), "a form's own button asks in any language");
  assert.ok(click({ kind: "link", name: "Delete item" }));
});

test("harmless clicks don't ask", () => {
  for (const name of ["Next", "12 posts", "Facebook", "Sort by: price", "Menu"]) assert.equal(click(button(name)), "", name);
  assert.equal(click({ kind: "link", name: "How to send a parcel" }), "");
  assert.equal(click(button("Accept all", { consent: true, submit: true })), "");
  assert.equal(click(button("Go", { submit: true, search: true })), "");
  assert.equal(click({ kind: "field", name: "Message" }), "");
  assert.equal(click({ kind: "gone" }), "");
});

test("Enter and Delete follow what has the focus", () => {
  const key = (keys, target) => commitLabel({ action: "key", keys }, target, url);
  assert.ok(key("Enter", { kind: "field", name: "" }));
  assert.ok(key("ctrl+Enter", { kind: "field", name: "", choosing: true }));
  assert.equal(key("Enter", { kind: "field", name: "", choosing: true }), "");
  assert.equal(key("Enter", { kind: "field", name: "", search: true }), "");
  assert.ok(key("Space", button("Send")));
  assert.equal(key("Space", { kind: "field", name: "" }), "");
  assert.ok(key("Delete", { kind: "other", name: "" }));
  assert.equal(key("Backspace", { kind: "field", name: "" }), "");
  assert.equal(canCommit({ action: "key", keys: "ArrowDown" }), false);
  assert.equal(canCommit({ action: "type", text: "x" }), false);
});

test("pages an extension can't read say so plainly", () => {
  assert.match(unreadable("The extensions gallery cannot be scripted."), /can't be read/);
  assert.match(unreadable("Frame with ID 0 is showing error page"), /didn't load/);
  assert.equal(unreadable("No tab with id: 4"), null);
});

test("a button inside an embedded part says which site it's in", () => {
  assert.equal(commitLabel({ action: "click", ref: 1002 }, button("Pay"), url, "pay.example"), 'Click "Pay" on shop.example (inside pay.example)');
});

test("embedded parts keep their number, and adverts are left out", () => {
  const frame = (frameId, u) => ({ frameId, result: u ? { url: u } : null });
  const first = numberFrames([frame(0, null), frame(7, "https://www.book.example/w"), frame(8, "https://ad.doubleclick.net/x"), frame(9, "https://pay.example")]);
  assert.deepEqual(first.parts, [{ frameId: 7, part: 1, site: "book.example" }, { frameId: 9, part: 2, site: "pay.example" }]);
  const later = numberFrames([frame(12, "https://new.example"), frame(9, "https://pay.example")], first.numbers);
  assert.deepEqual(later.parts.map((p) => [p.frameId, p.part]), [[12, 3], [9, 2]]);
  assert.deepEqual(splitRef(2014), { part: 2, local: 14 });
  assert.deepEqual(splitRef(14), { part: 0, local: 14 });
});
