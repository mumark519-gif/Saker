import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';

const require = createRequire(import.meta.url);
const code = ts.transpileModule(readFileSync(new URL('../src/components/ChatRoutingControl.tsx', import.meta.url), 'utf8'), {
  compilerOptions: {module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2020},
}).outputText;
const tick = () => new Promise(resolve => setImmediate(resolve));
function harness(getProviders) {
  const state = [], effects = [], selected = []; let cursor = 0;
  const hooks = {
    useState(initial) {const i = cursor++; if (!(i in state)) state[i] = initial; return [state[i], value => {state[i] = typeof value === 'function' ? value(state[i]) : value;}];},
    useEffect(callback, deps) {const i = cursor++, old = effects[i]; if (!old || deps.some((value, index) => value !== old.deps[index])) {old?.cleanup?.(); effects[i] = {deps, cleanup: callback()};}},
  };
  const module = {exports: {}};
  new Function('require', 'module', 'exports', code)(name => name === 'react' ? hooks : name === '../lib/api' ? {getProviders} : require(name), module, module.exports);
  return {selected, render(props = {}) {cursor = 0; return module.exports.default({open: true, onToggle() {}, onSelect: value => selected.push(value), ...props});}, dispose() {effects.forEach(effect => effect?.cleanup?.());}};
}
function find(tree, predicate) {
  if (!React.isValidElement(tree)) return;
  if (predicate(tree)) return tree;
  for (const child of React.Children.toArray(tree.props.children)) {const found = find(child, predicate); if (found) return found;}
}
const option = (tree, name) => find(tree, node => node.type === 'button' && renderToStaticMarkup(node).includes(`<strong>${name}</strong>`));

test('Chat routing defaults to Auto and provider discovery is lazy', () => {
  let calls = 0;
  const view = harness(async () => {calls++; return {providers: []};});
  const tree = view.render({open: false});
  assert.match(renderToStaticMarkup(tree), />Auto</);
  assert.equal(calls, 0);
  view.dispose();
});

test('Chat offers only server-configured supported providers and clears overrides with Auto', async () => {
  const view = harness(async () => ({providers: ['openai', 'openai', 'anthropic', 'invented-provider']}));
  view.render(); await tick(); const tree = view.render();
  assert.ok(option(tree, 'openai')); assert.ok(option(tree, 'anthropic'));
  assert.equal(option(tree, 'falcon'), undefined);
  assert.equal(option(tree, 'invented-provider'), undefined);
  option(tree, 'openai').props.onClick(); option(tree, 'Auto').props.onClick();
  assert.deepEqual(view.selected, ['openai', undefined]);
  assert.doesNotMatch(renderToStaticMarkup(tree), /gpt-astra|kimi-k3|falcon-fable/);
  view.dispose();
});

test('Chat provider errors remain retryable without disabling Auto or inventing options', async () => {
  let failed = true;
  const view = harness(async () => {if (failed) throw Error('Provider list unavailable'); return {providers: ['falcon']};});
  view.render(); await tick(); let tree = view.render();
  assert.match(renderToStaticMarkup(tree), /Provider list unavailable/);
  assert.ok(option(tree, 'Auto')); assert.equal(option(tree, 'falcon'), undefined);
  failed = false;
  find(tree, node => node.type === 'button' && node.props.children === 'Retry providers').props.onClick();
  view.render(); await tick(); tree = view.render();
  assert.ok(option(tree, 'falcon'));
  assert.doesNotMatch(renderToStaticMarkup(tree), /Provider list unavailable/);
  view.dispose();
});

test('Closed routing controls ignore stale discovery and malformed catalog data', async () => {
  let finish;
  const view = harness(() => new Promise(resolve => {finish = resolve;}));
  view.render(); view.render({open: false}); finish({providers: ['openai']}); await tick();
  view.render(); finish({providers: [42]}); await tick();
  const tree = view.render();
  assert.equal(option(tree, 'openai'), undefined);
  assert.match(renderToStaticMarkup(tree), /Configured providers are unavailable/);
  view.dispose();
});
