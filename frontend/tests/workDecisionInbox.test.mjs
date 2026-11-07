import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { decisionReviewState } from '../src/lib/workDecision.ts';

const require = createRequire(import.meta.url);
const compiled = ts.transpileModule(readFileSync(new URL('../src/components/WorkDecisionInbox.tsx', import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
}).outputText;
const tick = () => new Promise(resolve => setImmediate(resolve));
const entry = { job_id: 'exact-run', job_title: '<Reviewed update>', step_title: 'Prepare external action', capability: 'external',
  decision: { id: 'decision', status: 'pending', risk_level: 3, requires_second_confirmation: true,
    requested_at: new Date(Date.now() - 10000).toISOString(), expires_at: new Date(Date.now() + 60000).toISOString() } };
const page = { decisions: [entry], offset: 0, limit: 25, has_more: true };

function harness(load) {
  const state = [], cleanups = [], opened = [];
  let cursor = 0, mounted = false, busy = false;
  const hooks = {
    useState(initial) { const index = cursor++; if (!(index in state)) state[index] = typeof initial === 'function' ? initial() : initial;
      return [state[index], value => { state[index] = typeof value === 'function' ? value(state[index]) : value; }]; },
    useRef(initial) { const index = cursor++; if (!(index in state)) state[index] = { current: initial }; return state[index]; },
    useEffect(callback) { if (!mounted) cleanups.push(callback()); },
  };
  const module = { exports: {} };
  globalThis.window = { setInterval() { return 1; }, clearInterval() {} };
  new Function('require', 'module', 'exports', compiled)(name => name === 'react' ? hooks : name === '../lib/api' ? { listWorkDecisions: load }
    : name === '../lib/workDecision' ? { decisionReviewState } : require(name), module, module.exports);
  function render() { cursor = 0; const tree = module.exports.default({ busy, onOpenRun: id => opened.push(id) }); mounted = true; return tree; }
  return { render, opened, state, html: () => renderToStaticMarkup(render()), setBusy(value) { busy = value; }, unmount() { cleanups.forEach(fn => fn?.()); } };
}
function find(tree, label) {
  if (!React.isValidElement(tree)) return undefined;
  if (tree.type === 'button' && tree.props.children === label) return tree;
  for (const child of React.Children.toArray(tree.props.children)) { const found = find(child, label); if (found) return found; }
}

test('loading and failed requests are explicit, preserve retry, and never fake an empty queue', async () => {
  let fail = true;
  const h = harness(async () => { if (fail) throw Error('Disconnected'); return { ...page, decisions: [], has_more: false }; });
  assert.match(h.html(), /Loading Decisions/);
  await tick();
  assert.match(h.html(), /role="alert">Disconnected/);
  assert.doesNotMatch(h.html(), /No outstanding/);
  fail = false; find(h.render(), 'Retry Decisions').props.onClick(); await tick();
  assert.match(h.html(), /No outstanding Run-step Decisions on this page/);
});

test('review opens exact Run and never exposes an inbox approve action', async () => {
  const h = harness(async () => page); h.render(); await tick();
  const html = h.html();
  assert.match(html, /&lt;Reviewed update&gt;|second confirmation required/);
  assert.doesNotMatch(html, />Approve|>Reject/);
  find(h.render(), 'Review Run').props.onClick(); assert.deepEqual(h.opened, ['exact-run']);
  h.setBusy(true); assert.equal(find(h.render(), 'Review Run').props.disabled, true);
});

test('pagination follows server offsets and refreshed errors disable stale review', async () => {
  const calls = [];
  const h = harness(async offset => { calls.push(offset); if (calls.length === 3) throw Error('Refresh denied'); return { ...page, offset }; });
  h.render(); await tick(); find(h.render(), 'Next Decisions').props.onClick(); await tick();
  assert.deepEqual(calls, [0, 25]); assert.match(h.html(), /Page 2/);
  find(h.render(), 'Refresh Decisions').props.onClick(); await tick();
  assert.equal(find(h.render(), 'Review Run').props.disabled, true);
  assert.match(h.html(), /Refresh denied/);
});

test('disposed inbox suppresses an in-flight response', async () => {
  let finish;
  const h = harness(() => new Promise(resolve => { finish = resolve; })); h.render();
  h.unmount(); finish(page); await tick(); assert.equal(h.state[0], null);
});
