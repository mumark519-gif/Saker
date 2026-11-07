import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';

const require = createRequire(import.meta.url);
const code = ts.transpileModule(readFileSync(new URL('../src/components/GitHubConnectorWorkspace.tsx', import.meta.url), 'utf8'), {
  compilerOptions: {module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX},
}).outputText;
const tick = () => new Promise(resolve => setImmediate(resolve));
function harness(api, connector = {connection_status: 'connected', metadata: {account_login: 'owner'}}) {
  const state = []; let cursor = 0, loaded = false, cleanup;
  const hooks = {
    useState(initial) {const i = cursor++; if (!(i in state)) state[i] = initial; return [state[i], value => {state[i] = typeof value === 'function' ? value(state[i]) : value;}];},
    useRef(initial) {const i = cursor++; return state[i] ??= {current: initial};},
    useEffect(callback) {if (!loaded) {loaded = true; cleanup = callback();}},
  };
  const module = {exports: {}};
  new Function('require', 'module', 'exports', code)(name => name === 'react' ? hooks : name === '../lib/api' ? api : require(name), module, module.exports);
  return {render() {cursor = 0; return module.exports.default({connector, onChanged: async () => {}});}, dispose() {cleanup?.();}};
}
function find(tree, predicate) {
  if (!React.isValidElement(tree)) return;
  if (predicate(tree)) return tree;
  for (const child of React.Children.toArray(tree.props.children)) {const found = find(child, predicate); if (found) return found;}
}
const button = (tree, label) => find(tree, node => node.type === 'button' && node.props.children === label);
const pending = {id: 'exact-action', status: 'pending_approval', operation: 'create_issue', parameters: {title: 'Reviewed'}};

test('GitHub history failure is not empty success and retry restores authoritative approval controls', async () => {
  let fail = true;
  const view = harness({listGitHubActions: async () => {if (fail) throw Error('History denied'); return [pending];}});
  assert.match(renderToStaticMarkup(view.render()), /Loading GitHub history/);
  await tick(); let tree = view.render();
  assert.match(renderToStaticMarkup(tree), /History denied/);
  assert.doesNotMatch(renderToStaticMarkup(tree), /No GitHub operations yet/);
  assert.equal(button(tree, 'Run read operation').props.disabled, true);
  fail = false; button(tree, 'Refresh history').props.onClick(); await tick(); tree = view.render();
  assert.doesNotMatch(renderToStaticMarkup(tree), /History denied/);
  assert.equal(button(tree, 'Approve exact action').props.disabled, false);
  view.dispose();
});

test('GitHub approval is single-flight before rerender and rejection remains visible for recovery', async () => {
  let calls = 0, reject;
  const view = harness({listGitHubActions: async () => [pending], approveGitHubAction: id => {
    assert.equal(id, pending.id); calls++; return new Promise((resolve, fail) => {reject = fail;});
  }});
  view.render(); await tick(); const click = button(view.render(), 'Approve exact action').props.onClick;
  click(); click(); assert.equal(calls, 1);
  assert.equal(button(view.render(), 'Disconnect').props.disabled, true);
  reject(Error('Approval denied')); await tick();
  assert.match(renderToStaticMarkup(view.render()), /Approval denied/);
  assert.equal(button(view.render(), 'Approve exact action').props.disabled, false);
  view.dispose();
});

test('GitHub disconnect failure is caught and retains the connected state for explicit retry', async () => {
  let calls = 0;
  const view = harness({listGitHubActions: async () => [], disconnectConnector: async id => {
    assert.equal(id, 'github'); calls++; throw Error('Disconnect failed');
  }});
  view.render(); await tick(); button(view.render(), 'Disconnect').props.onClick(); await tick();
  assert.equal(calls, 1);
  assert.match(renderToStaticMarkup(view.render()), /Disconnect failed/);
  assert.match(renderToStaticMarkup(view.render()), /Connected as owner/);
  assert.equal(button(view.render(), 'Disconnect').props.disabled, false);
  view.dispose();
});

test('GitHub successful approval with failed refresh disables stale approval without repeating the write', async () => {
  let reads = 0, writes = 0;
  const view = harness({listGitHubActions: async () => {if (++reads > 1) throw Error('Refresh failed'); return [pending];}, approveGitHubAction: async () => {writes++;}});
  view.render(); await tick(); button(view.render(), 'Approve exact action').props.onClick(); await tick();
  assert.equal(writes, 1);
  assert.equal(button(view.render(), 'Approve exact action').props.disabled, true);
  assert.match(renderToStaticMarkup(view.render()), /refresh before another action/);
  view.dispose();
});

test('GitHub successful connection preserves a newer token draft without submitting it', async () => {
  let finish; const submitted = [];
  const view = harness({connectGitHub: token => {submitted.push(token); return new Promise(resolve => {finish = resolve;});}}, {connection_status: 'configured'});
  view.render(); await tick();
  const tokenInput = () => find(view.render(), node => node.type === 'input' && node.props.type === 'password');
  tokenInput().props.onChange({target: {value: 'submitted-fixture-token'}});
  button(view.render(), 'Verify and connect').props.onClick();
  tokenInput().props.onChange({target: {value: 'newer-fixture-token'}});
  finish(); await tick();
  assert.deepEqual(submitted, ['submitted-fixture-token']);
  assert.equal(tokenInput().props.value, 'newer-fixture-token');
  view.dispose();
});

test('GitHub saved verification is single-flight, sends no token from the form and reports failure', async () => {
  let calls = 0, reject;
  const view = harness({verifySavedGitHub: (...args) => {
    assert.deepEqual(args, []); calls++; return new Promise((resolve, fail) => {reject = fail;});
  }}, {installed: true, connection_status: 'configured'});
  view.render(); await tick();
  const click = button(view.render(), 'Verify saved configuration').props.onClick;
  click(); click(); assert.equal(calls, 1);
  assert.equal(button(view.render(), 'Verify saved configuration').props.disabled, true);
  reject(Error('Saved verification failed')); await tick();
  assert.match(renderToStaticMarkup(view.render()), /Saved verification failed/);
  assert.equal(button(view.render(), 'Verify saved configuration').props.disabled, false);
  view.dispose();
});
