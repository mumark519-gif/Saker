import { test } from "node:test";
import assert from "node:assert/strict";
import { markdown } from "../md.js";
import { findIn, describeFind, stepLabel, words } from "../tools.js";

test("answers render as safe Markdown", () => {
  const html = markdown("## Best pick\n**AirBeat** is *great* — see [the page](https://shop.example/x) or https://www.example.com/a.\n\n- one\n- two `code`\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n<script>alert(1)</script> [bad](javascript:alert(1))");
  assert.match(html, /<h4>Best pick<\/h4>/);
  assert.match(html, /<strong>AirBeat<\/strong> is <em>great<\/em>/);
  assert.match(html, /<a href="https:\/\/shop.example\/x" target="_blank" rel="noopener">the page<\/a>/);
  assert.match(html, /<a href="https:\/\/www.example.com\/a"[^>]*>example.com\/a<\/a>\./);
  assert.match(html, /<ul><li>one<\/li><li>two <code>code<\/code><\/li><\/ul>/);
  assert.match(html, /<table><thead><tr><th>A<\/th><th>B<\/th><\/tr><\/thead><tbody><tr><td>1<\/td><td>2<\/td><\/tr>/);
  assert.ok(!html.includes("<script>") && html.includes("&lt;script&gt;"));
  assert.ok(!html.includes("javascript:alert") || !/href="javascript/.test(html));
  assert.equal(markdown("```\n<b>x</b>\n```"), "<pre><code>&lt;b&gt;x&lt;/b&gt;</code></pre>");
  assert.match(markdown("1. first\n2. second"), /<ol><li>first<\/li><li>second<\/li><\/ol>/);
  assert.match(markdown("- [x] done\n- [ ] todo"), /class="box on"/);
});

test("find picks the controls and text that match", () => {
  const page = { items: ["[1] button: Add to cart", "[2] link: Help", "[3] search field: Search products"], text: "Price PKR 4,799\nAdd to cart now\nShipping" };
  const found = findIn(page, "the search box");
  assert.deepEqual(found.items, ["[3] search field: Search products"]);
  assert.deepEqual(words("Add to cart"), ["add", "cart"]);
  assert.match(describeFind(findIn(page, "add to cart"), "add to cart"), /\[1\] button: Add to cart[\s\S]*- Add to cart now/);
  assert.match(describeFind(findIn(page, "refund policy"), "refund policy"), /Nothing on this page matches/);
  assert.equal(stepLabel({ action: "find", query: "price" }), 'looking for "price"');
});
