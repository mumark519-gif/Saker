import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/components/MissionCancellationRecovery.tsx', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
const module = { exports: {} };
new Function('require', 'module', 'exports', compiled)(require, module, module.exports);
const Recovery = module.exports.default;
const mission = states => ({ status: 'cancelled', runs: states.map(status => ({ job: { status } })) });
const render = (value, busy = false) => renderToStaticMarkup(React.createElement(Recovery, { mission: value, busy, onRetry() {} }));

test('interrupted cancellation offers an honest retry only for unfinished linked Runs', () => {
  const html = render(mission(['running', 'pending', 'completed', 'cancelled', 'needs_attention']));
  assert.match(html, /role="alert"/);
  assert.match(html, /2 linked Run/);
  assert.match(html, /external actions are not undone/);
  assert.match(html, /Retry cancellation/);
  assert.equal(render(mission(['completed', 'cancelled', 'needs_attention'])), '');
  assert.equal(render({ ...mission(['running']), status: 'active' }), '');
});

test('retry is disabled during mutation and invokes the provided cancellation action', () => {
  assert.match(render(mission(['paused']), true), /disabled=""/);
  let calls = 0;
  const tree = Recovery({ mission: mission(['failed']), busy: false, onRetry: () => calls++ });
  React.Children.toArray(tree.props.children).find(child => child.type === 'button').props.onClick();
  assert.equal(calls, 1);
});

test('server aggregate reveals unfinished Runs outside the bounded snapshot', () => {
  assert.match(render({...mission(['cancelled']),outstanding_run_count:3}),/3 linked Run/);
  assert.equal(render({...mission(['pending']),outstanding_run_count:0}), '');
});
