import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import rehypeHighlight from 'rehype-highlight';
const require=createRequire(import.meta.url);
const dependencies={'react-markdown':Markdown,'remark-gfm':remarkGfm,'remark-math':remarkMath,'rehype-katex':rehypeKatex,'rehype-highlight':rehypeHighlight};
const code=ts.transpileModule(readFileSync(new URL('../src/components/ResponseContent.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020,jsx:ts.JsxEmit.ReactJSX,esModuleInterop:true}}).outputText;
const module={exports:{}};
new Function('require','module','exports',code)(name=>dependencies[name]||require(name),module,module.exports);
const html=text=>renderToStaticMarkup(React.createElement(module.exports.default,{text}));
test('incomplete and complete streamed fences remain syntax-highlighted code',()=>{
  for(const text of ['```python\nprint(1)','```python\nprint(1)\n```']){
    const output=html(text);assert.match(output,/<pre>/);assert.match(output,/language-python/);assert.match(output,/Copy code/);assert.match(output,/hljs-number/);
  }
});
test('untrusted code is escaped and raw model HTML is not executed',()=>{
  assert.match(html('```html\n<script>alert(1)</script>'),/&lt;/);assert.doesNotMatch(html('<script>alert(1)</script>'),/<script>/);
  assert.doesNotMatch(html('[unsafe](javascript:alert%281%29)'),/href=/);
});
test('closing a streamed fence restores following paragraphs',()=>{
  assert.match(html('```js\nconst value = 1;\n```\nExplanation'),/<p>Explanation<\/p>/);
});
test('tables are semantic and keyboard-scrollable during streamed short rows',()=>{
  const output=html('| Choice | Risk |\n| --- | --- |\n| A | Low |\n| B |');
  assert.match(output,/role="region"/);assert.match(output,/tabindex="0"/);assert.match(output,/<th scope="col">Choice/);assert.match(output,/<td>B<\/td>/);
});
test('escaped pipes stay within cells and incomplete delimiters stay prose',()=>{
  assert.equal((html('| A | B |\n| --- | --- |\n| x \\| y | z |').match(/<td>/g)||[]).length,2);
  assert.doesNotMatch(html('| A | B |\n| --'),/<table>/);
});
test('mathematics, checklists, nested lists and quotes use semantic rendering',()=>{
  const output=html('$x^2$\n\n- [x] Done\n- Parent\n  - Child\n\n> Evidence');
  assert.match(output,/class="katex"/);assert.match(output,/<math/);assert.match(output,/type="checkbox"/);assert.match(output,/<blockquote>/);
});
test('image references do not load untrusted remote tracking pixels',()=>{
  const output=html('![Chart](https://example.com/private-tracker.png)');assert.doesNotMatch(output,/<img/);assert.match(output,/href="https:\/\/example.com\/private-tracker.png"/);
});
test('credential-bearing links are not navigable',()=>{
  assert.doesNotMatch(html('[source](https://user:secret@example.com/)'),/href=/);
});
test('footnote citations and backlinks preserve local navigation and accessibility attributes',()=>{
  const output=html('A sourced finding.[^note]\n\n[^note]: Supporting evidence.');
  assert.match(output,/href="#response-[^"]+-fn-note"/);
  assert.match(output,/id="response-[^"]+-fnref-note"/);
  assert.match(output,/href="#response-[^"]+-fnref-note"/);
  const label=output.match(/aria-describedby="([^"]+)"/)[1];
  assert.ok(output.includes(`id="${label}"`));
  assert.doesNotMatch(output,/target="_blank"/);
});
test('identical footnote labels in different responses do not share DOM IDs',()=>{
  const text='Finding.[^same]\n\n[^same]: Evidence.';
  const output=renderToStaticMarkup(React.createElement(React.Fragment,null,
    React.createElement(module.exports.default,{text}),React.createElement(module.exports.default,{text})));
  const ids=[...output.matchAll(/\bid="([^"]+)"/g)].map(match=>match[1]);
  assert.equal(new Set(ids).size,ids.length);
  const targets=[...output.matchAll(/href="#([^"]+)"/g)].map(match=>match[1]);
  for(const target of targets)assert.ok(ids.includes(target));
});
test('source URLs preserve parentheses and safe external-link attributes',()=>{
  const output=html('[Source](https://example.com/report_(2026))');
  assert.match(output,/href="https:\/\/example.com\/report_\(2026\)"/);
  assert.match(output,/rel="noopener noreferrer"/);
});
test('response headings retain hierarchy below the conversation title',()=>{
  const output=html('# Findings\n\n## Evidence\n\n### Details');
  assert.match(output,/<h2>Findings<\/h2>/);assert.match(output,/<h3>Evidence<\/h3>/);assert.match(output,/<h4>Details<\/h4>/);
});
test('long code offers native keyboard-accessible disclosure without hiding streamed text automatically',()=>{
  const body=Array.from({length:45},(_,i)=>`line ${i+1}`).join('\n');
  const output=html('```text\n'+body+'\n```');
  assert.match(output,/<details class="response-code-details" open="">/);
  assert.match(output,/<summary>Code listing · 45 lines<\/summary>/);
  assert.match(output,/line 45/);assert.match(output,/Copy code/);
  assert.doesNotMatch(html('```text\nshort\n```'),/<details/);
});
test('numeric tables offer an optional signed chart without inventing or hiding data',()=>{
  const output=html('| Period | Growth |\n| --- | --- |\n| A | -10% |\n| B | 0% |\n| C | 20% |');
  assert.match(output,/Chart preview · Growth/);assert.match(output,/not independently verified/);
  assert.match(output,/left:25%;width:25%/);assert.match(output,/left:50%;width:50%/);
  assert.match(output,/<strong>-10%<\/strong>/);assert.match(output,/<table>/);
});
test('mixed units, incomplete rows and nonnumeric values cannot produce misleading charts',()=>{
  for(const values of [['10%','20','30%'],['10','unknown','30'],['10','20','']]) {
    const output=html('| Period | Value |\n| --- | --- |\n'+values.map((value,i)=>`| ${i} | ${value} |`).join('\n'));
    assert.doesNotMatch(output,/Chart preview/);assert.match(output,/<table>/);
  }
});
