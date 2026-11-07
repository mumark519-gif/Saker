import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { workActivityLabel } from '../src/lib/workActivity.ts';

const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/components/WorkTrail.tsx', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
const module = { exports: {} };
new Function('require', 'module', 'exports', compiled)(name => name === '../lib/workActivity' ? { workActivityLabel } : require(name), module, module.exports);
const WorkTrail = module.exports.default;

test('Trail renders real persisted general Run events, timestamps and escaped evidence', () => {
  const html = renderToStaticMarkup(React.createElement(WorkTrail, {
    events: [{ id: 71, type: 'STEP_RETURNED_AFTER_STOP', message: 'Review destination before retrying.', created_at: '2026-09-30T12:00:00Z', payload: { verified: false, response: '<script>unsafe()</script>' } }],
    refreshing: false, onRefresh() {},
  }));
  assert.match(html, /Response received after cancellation/);
  assert.match(html, /2026-09-30T12:00:00Z/);
  assert.match(html, /Review destination before retrying/);
  assert.match(html, /verified/);
  assert.match(html, /false/);
  assert.match(html, /&lt;script&gt;/);
  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /Refresh Run/);
});

test('Trail has an honest empty state and disables refresh while busy', () => {
  const html = renderToStaticMarkup(React.createElement(WorkTrail, { refreshing: true, onRefresh() {} }));
  assert.match(html, /No activity has been recorded/);
  assert.match(html, /disabled=""/);
});
