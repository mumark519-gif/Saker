import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/components/WorkDecisionControls.tsx', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
const module = { exports: {} };
const stateModule = { exports: {} };
const stateSource = readFileSync(new URL('../src/lib/workDecision.ts', import.meta.url), 'utf8');
const stateCompiled = ts.transpileModule(stateSource, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
new Function('require', 'module', 'exports', stateCompiled)(require, stateModule, stateModule.exports);
new Function('require', 'module', 'exports', compiled)(
  name => name === '../lib/workDecision' ? stateModule.exports : require(name), module, module.exports,
);
const Controls = module.exports.default;
const render = (decision, busy = false) => renderToStaticMarkup(React.createElement(Controls, {
  decision: { status: 'pending', risk_level: 2, requested_at: new Date(Date.now() - 1000).toISOString(), ...decision },
  busy, onApprove() {}, onReject() {}, onRefresh() {},
}));

test('fresh Decisions show a real deadline and permit review approval', () => {
  const html = render({ expires_at: new Date(Date.now() + 60000).toISOString() });
  assert.match(html, /<time dateTime=/);
  assert.match(html, /<button class="primary-button">Approve level 2/);
  assert.doesNotMatch(html, /Request fresh review/);
});

test('expired, missing, invalid and future-clock Decisions fail closed and offer fresh review', () => {
  for (const decision of [
    { expires_at: new Date(Date.now() - 1000).toISOString() },
    { status: 'expired', expires_at: new Date(Date.now() + 60000).toISOString() },
    {}, { expires_at: 'invalid' },
    { requested_at: new Date(Date.now() + 1000).toISOString(), expires_at: new Date(Date.now() + 60000).toISOString() },
    { requested_at: undefined, expires_at: new Date(Date.now() + 60000).toISOString() },
  ]) {
    const html = render(decision);
    assert.match(html, /disabled="">Approve/);
    assert.match(html, /Request fresh review/);
    assert.match(html, /does not approve or execute/);
  }
});

test('review state uses server timestamps without duplicating a fixed lifetime', () => {
  const moment = Date.parse('2026-10-01T12:00:00Z');
  const review = stateModule.exports.decisionReviewState({
    status: 'pending', requested_at: '2026-10-01T11:00:00', expires_at: '2026-10-01T13:00:00Z',
  }, moment);
  assert.equal(review.valid, true);
  assert.equal(review.expired, false);
  assert.equal(stateModule.exports.decisionReviewState({
    status: 'pending', requested_at: '2026-10-01T11:00:00', expires_at: '2026-10-01T12:00:00Z',
  }, moment).valid, false);
});

test('busy review disables all action controls', () => {
  const html = render({ status: 'expired' }, true);
  assert.match(html, /disabled="">Request fresh review/);
  assert.match(html, /disabled="">Reject/);
});

test('destructive reviews require a separate confirmation instead of immediate approval', () => {
  const html = render({ requires_second_confirmation: true, expires_at: new Date(Date.now() + 60000).toISOString() });
  assert.match(html, /Destructive action/);
  assert.match(html, /Review second confirmation/);
  assert.doesNotMatch(html, />Approve level/);
  assert.doesNotMatch(html, />Confirm destructive action/);
});

test('exact action review exposes the persisted destination rather than an opaque session ID', () => {
  const details = stateModule.exports.decisionActionDetails({
    capability: 'browser.click', risk_level: 2,
    input: { target_url: 'https://example.com/checkout', session_id: 'opaque-session',
      target_element: { name: 'Buy now' } },
  });
  assert.equal(details.target_url, 'https://example.com/checkout');
  assert.equal(details.target_element.name, 'Buy now');
  assert.equal(Object.hasOwn(details, 'session_id'), false);
});
