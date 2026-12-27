import assert from "node:assert/strict";
import test from "node:test";
import { canCommit, commitLabel, unreadable } from "../tools.js";

const url = "https://www.shop.example/cart";
const button = (name, more = {}) => ({ kind: "button", name, ...more });
const click = (target) => commitLabel({ action: "click", ref: 1 }, target, url);

test("clicks that send, buy, delete or submit ask first", () => {
  assert.equal(click(button("Send ‪(Ctrl-Enter)‬")), 'Click "Send ‪(Ctrl-Enter)‬" on shop.example');
  for (const name of ["Post", "Buy now", "Place your order", "Delete", "Confirm booking", "Unsubscribe"]) assert.ok(click(button(name)), name);
  assert.ok(click(button("Weiter", { submit: true })), "a form's own button asks in any language");
  assert.ok(click({ kind: "link", name: "Delete item" }));
  assert.ok(click({ kind: "frame", name: "" }), "can't see inside another site's frame: ask");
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
