import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { marked } from "marked";
import markedKatex from "marked-katex-extension";

// Prices must stay text; real math still renders. (Both apps use the same rule.)
test("dollar amounts are not math, $x$ and $$x$$ are", async () => {
  for (const file of ["../src/work/Markdown.tsx", "../../../code/apps/web/src/components/ChatMarkdown.tsx"]) {
    const source = await readFile(new URL(file, import.meta.url), "utf8");
    assert.match(source, /nonStandard: false/, `${file} must use the standard math rule`);
    assert.match(source, /normalizeTexDelimiters\(text\)/, `${file} must render \\( \\) and \\[ \\] math`);
  }
  marked.use(markedKatex({ throwOnError: false, output: "mathml", nonStandard: false }));
  for (const text of ["From $3.00 to $3.50 a piece.", "It costs $5, or $10 for two.", "Budget: $1,200 - $1,500"]) {
    assert.ok(!marked.parse(text).includes("<math"), text);
  }
  assert.ok(marked.parse("Energy is $E=mc^2$ here.").includes("<math"));
  assert.ok(marked.parse("$$\\int_0^1 x\\,dx$$").includes("<math"));
});
