import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

const require = createRequire(import.meta.url);
const compiled = ts.transpileModule(readFileSync(new URL('../src/components/MissionFinanceConditionControls.tsx', import.meta.url), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
}).outputText;
const tick = () => new Promise(resolve => setImmediate(resolve));
const alert = { id: 'alert', symbol: 'NVDA', condition: 'above', threshold: 100, status: 'active' };
const mission = { id: 'mission', status: 'active', finance_condition: { alert_id: 'alert', max_runs: 2, after_event_id: 9 } };

// Lightweight state/effect harness: tests component callbacks and rendered output,
// not browser focus, DOM events, or React's lifecycle implementation.
function harness(api, initialMission = mission) {
  const state = [], effects = [], cleanups = [];
  let cursor = 0, effectCursor = 0, currentMission = initialMission;
  const saved = [];
  const hooks = {
    useState(initial) {
      const index = cursor++;
      if (!(index in state)) state[index] = initial;
      return [state[index], value => { state[index] = typeof value === 'function' ? value(state[index]) : value; }];
    },
    useEffect(callback, deps) {
      const index = effectCursor++;
      if (!effects[index] || deps.some((value, i) => value !== effects[index][i])) {
        cleanups[index]?.();
        effects[index] = deps;
        cleanups[index] = callback();
      }
    },
  };
  const module = { exports: {} };
  new Function('require', 'module', 'exports', compiled)(name => name === 'react' ? hooks : name === '../lib/api' ? api : require(name), module, module.exports);
  function render() {
    cursor = 0; effectCursor = 0;
    return module.exports.default({ mission: currentMission, onSaved(updated) { saved.push(updated); currentMission = updated; } });
  }
  return { render, saved, html: () => renderToStaticMarkup(render()), unmount: () => cleanups.forEach(fn => fn?.()) };
}
function find(tree, predicate) {
  if (!React.isValidElement(tree)) return undefined;
  if (predicate(tree)) return tree;
  for (const child of React.Children.toArray(tree.props.children)) {
    const found = find(child, predicate);
    if (found) return found;
  }
}
const button = (tree, text) => find(tree, node => node.type === 'button' && node.props.children === text);

test('loading, empty, failed alert loading and refresh are explicit', async () => {
  let fail = true;
  const h = harness({ listFinanceAlerts: async () => { if (fail) throw Error('Disconnected'); return []; } });
  assert.match(h.html(), /Loading Finance alerts/);
  await tick();
  assert.match(h.html(), /role="alert">Disconnected/);
  fail = false;
  button(h.render(), 'Refresh alerts').props.onClick();
  h.render(); await tick();
  assert.match(h.html(), /Create a threshold alert/);
  assert.doesNotMatch(h.html(), /Disconnected/);
});

test('save submits exact selected alert and cap, then applies server state', async () => {
  const calls = [];
  const updated = { ...mission, finance_condition: { alert_id: 'alert', max_runs: 3, after_event_id: 10 } };
  const h = harness({ listFinanceAlerts: async () => [alert], configureWorkMissionFinanceCondition: async (...args) => { calls.push(args); return updated; } });
  h.render(); await tick();
  find(h.render(), node => node.type === 'input').props.onChange({ target: { value: '3' } });
  button(h.render(), 'Save Finance condition').props.onClick();
  assert.match(h.html(), /fieldset disabled/);
  await tick();
  assert.deepEqual(calls, [['mission', 'alert', 3]]);
  assert.deepEqual(h.saved, [updated]);
  assert.match(h.html(), /events after 10/);
});

test('invalid draft caps cannot save but do not prevent revocation', async () => {
  const calls = [];
  const h = harness({ listFinanceAlerts: async () => [alert], configureWorkMissionFinanceCondition: async (...args) => { calls.push(args); return { ...mission, finance_condition: null }; } });
  h.render(); await tick();
  find(h.render(), node => node.type === 'input').props.onChange({ target: { value: '0' } });
  assert.equal(button(h.render(), 'Save Finance condition').props.disabled, true);
  button(h.render(), 'Revoke Finance condition').props.onClick(); await tick();
  assert.deepEqual(calls, [['mission', null, 1]]);
  assert.doesNotMatch(h.html(), /Revoke Finance condition/);
});

test('save failures preserve persisted configuration and cancelled controls are disabled', async () => {
  const h = harness({ listFinanceAlerts: async () => [alert], configureWorkMissionFinanceCondition: async () => { throw Error('Permission denied'); } });
  h.render(); await tick();
  button(h.render(), 'Save Finance condition').props.onClick(); await tick();
  assert.match(h.html(), /role="alert">Permission denied/);
  assert.match(h.html(), /Saved alert: alert/);
  assert.equal(h.saved.length, 0);
  const cancelled = harness({ listFinanceAlerts: async () => [] }, { ...mission, status: 'cancelled' });
  assert.match(cancelled.html(), /fieldset disabled/);
});
