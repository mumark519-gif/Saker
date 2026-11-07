import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
const require = createRequire(import.meta.url);
const compiled = ts.transpileModule(readFileSync(new URL('../src/components/WorkProofLibrary.tsx', import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
}).outputText;
const tick = () => new Promise(resolve => setImmediate(resolve));
const page = { proof: [{ job_id: 'exact-run', title: '<Summary>', kind: 'general', completed_at: null }], offset: 0, limit: 25, inspected: 25, withheld: 24, has_more: true };
function harness(load) {
  const state = [], cleanups = [], opened = [];
  let cursor = 0, mounted = false;
  const hooks = {
    useState(initial) { const index = cursor++; if (!(index in state)) state[index] = typeof initial === 'function' ? initial() : initial;
      return [state[index], value => { state[index] = typeof value === 'function' ? value(state[index]) : value; }]; },
    useRef(initial) { const index = cursor++; if (!(index in state)) state[index] = { current: initial }; return state[index]; },
    useEffect(callback) { if (!mounted) cleanups.push(callback()); },
  };
  const module = { exports: {} };
  new Function('require', 'module', 'exports', compiled)(name => name === 'react' ? hooks : name === '../lib/api' ? { listWorkProof: load } : require(name), module, module.exports);
  function render() { cursor = 0; const tree = module.exports.default({ busy: false, onOpenRun: id => opened.push(id) }); mounted = true; return tree; }
  return { render, opened, state, html: () => renderToStaticMarkup(render()), unmount() { cleanups.forEach(fn => fn?.()); } };
}
function find(tree, label) {
  if (!React.isValidElement(tree)) return undefined;
  if (tree.type === 'button' && tree.props.children === label) return tree;
  for (const child of React.Children.toArray(tree.props.children)) { const found = find(child, label); if (found) return found; }
}
test('loading and failed Proof never invent an empty or completed result and retry recovers', async () => {
  let fail = true;
  const h = harness(async () => { if (fail) throw Error('Unavailable'); return page; });
  assert.match(h.html(), /Checking persisted Proof/); await tick();
  assert.match(h.html(), /role="alert"[^>]*>Unavailable/); assert.doesNotMatch(h.html(), /No available/);
  fail = false; find(h.render(), 'Retry Proof').props.onClick(); await tick();
  assert.match(h.html(), /&lt;Summary&gt;/);
  find(h.render(), 'Inspect Run Proof').props.onClick(); assert.deepEqual(h.opened, ['exact-run']);
});
test('empty withheld batch still offers continuation using candidate offsets', async () => {
  const calls = [];
  const h = harness(async offset => { calls.push(offset); return { ...page, proof: [], offset, withheld: 25 }; });
  h.render(); await tick();
  assert.match(h.html(), /More completed Run records remain/);
  assert.equal(find(h.render(), 'Next Proof batch').props.disabled, false);
  find(h.render(), 'Next Proof batch').props.onClick(); await tick();
  assert.deepEqual(calls, [0, 25]);
  assert.match(h.html(), /Batch 2/);
});
test('stale cards cannot open after failure and disposed requests cannot publish', async () => {
  let fail = false;
  const h = harness(async () => { if (fail) throw Error('Denied'); return page; });
  h.render(); await tick(); fail = true;
  find(h.render(), 'Refresh Proof').props.onClick(); await tick();
  assert.equal(find(h.render(), 'Inspect Run Proof').props.disabled, true);
  let resolve;
  const disposed = harness(() => new Promise(done => { resolve = done; }));
  disposed.render(); disposed.unmount(); resolve(page); await tick();
  assert.equal(disposed.state[0], null);
});
