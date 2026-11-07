import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/components/WorkRunControls.tsx', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
const module = { exports: {} };
new Function('require', 'module', 'exports', compiled)(require, module, module.exports);
const Controls = module.exports.default;
const render = job => renderToStaticMarkup(React.createElement(Controls, { job, busy: false, onResume() {}, onPause() {}, onCancel() {} }));

test('an active general worker cannot be resumed while pause is being settled', () => {
  const html = render({ kind: 'general', status: 'running', worker_active: true, pause_requested: true });
  assert.match(html, /disabled="">Continue/);
  assert.match(html, /disabled="">Pausing/);
  assert.match(html, />Cancel/);
});

test('settled pause can resume and failed general Runs retain bounded recovery controls', () => {
  assert.match(render({ kind: 'general', status: 'paused', worker_active: false, pause_requested: true }), /<button class="soft-button">Resume/);
  const html = render({ kind: 'general', status: 'failed', worker_active: false });
  assert.match(html, />Continue/);
  assert.match(html, />Cancel/);
  assert.doesNotMatch(html, />Pause/);
});

test('completed, cancelled and terminal coding failure do not offer unavailable actions', () => {
  for (const job of [{ status: 'completed' }, { status: 'needs_attention' }, { status: 'cancelled' }, { kind: 'coding_v1', status: 'failed' }]) {
    assert.doesNotMatch(render(job), /<button/);
  }
});
