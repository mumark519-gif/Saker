import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/components/ResearchLimitations.tsx', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
const module = { exports: {} };
new Function('require', 'module', 'exports', compiled)(require, module, module.exports);
const View = module.exports.default;
const render = run => renderToStaticMarkup(React.createElement(View, { run }));

test('source omission warnings and verification limits are visible', () => {
  const html = render({ warnings: ['Some invalid results were omitted.'] });
  assert.match(html, /Some invalid results were omitted/);
  assert.match(html, /do not independently establish/);
  assert.doesNotMatch(html, /Run status:/);
});
test('canonical status is persisted rather than a completion timer', () => {
  const html = render({ work_job_id: 'run', status: 'queued' });
  assert.match(html, /Run status: queued/);
  assert.match(html, /verified persisted steps/);
  assert.match(html, /Completion Proof is not available/);
});

test('verified Proof availability is explicit', () => {
  const html = render({ work_job_id: 'run', status: 'completed', proof_available: true });
  assert.match(html, /Persisted Proof is available/);
  assert.doesNotMatch(html, /Completion Proof is not available/);
});
test('provider warning text cannot inject markup', () => {
  const html = render({ warnings: ['<script>unsafe()</script>'] });
  assert.match(html, /&lt;script&gt;/);
  assert.doesNotMatch(html, /<script>/);
});
