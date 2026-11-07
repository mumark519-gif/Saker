import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
const require = createRequire(import.meta.url);
const module = { exports: {} };
const source = readFileSync(new URL('../src/components/DeferredView.tsx', import.meta.url), 'utf8');
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
new Function('require', 'module', 'exports', code)(require, module, module.exports);
const { deferredView, ViewLoadBoundary } = module.exports;

test('deferred response formatting keeps exact text readable and escaped while loading', () => {
  const View = deferredView(() => new Promise(() => {}), 'response formatting', props =>
    React.createElement('div', { 'aria-busy': true, className: 'response-pending' }, props.text));
  const html = renderToStaticMarkup(React.createElement(View, { text: '<script>untrusted</script>\nAnswer' }));
  assert.match(html, /response-pending/);
  assert.match(html, /&lt;script&gt;untrusted/);
  assert.match(html, /Answer/);
  assert.doesNotMatch(html, /<script>/);
});
test('a deferred surface does not load until rendered and announces real pending load', () => {
  let calls = 0;
  const View = deferredView(() => { calls++; return new Promise(() => {}); }, 'Finance');
  assert.equal(calls, 0);
  const html = renderToStaticMarkup(React.createElement(View, {}));
  assert.equal(calls, 1);
  assert.match(html, /role="status"/);
  assert.match(html, /Loading Finance/);
  assert.doesNotMatch(html, /completed|100%/);
});
test('load failure exposes explicit retry without raw exception details', () => {
  const boundary = new ViewLoadBoundary({ name: 'Maps', children: 'normal', onRetry() {} });
  boundary.state = ViewLoadBoundary.getDerivedStateFromError(new Error('private-details'));
  const html = renderToStaticMarkup(boundary.render());
  assert.match(html, /role="alert"/);
  assert.match(html, /Retry Maps/);
  assert.doesNotMatch(html, /private-details|normal/);
});
test('formatter load failure retains escaped response text alongside retry', () => {
  const boundary = new ViewLoadBoundary({name:'response formatting',children:'unloaded',onRetry(){},failureContent:React.createElement('div',{className:'response-pending'},'Observed answer <script>unsafe</script>')});
  boundary.state={failed:true};
  const html=renderToStaticMarkup(boundary.render());
  assert.match(html,/Observed answer/);assert.match(html,/&lt;script&gt;unsafe/);assert.match(html,/Retry response formatting/);
  assert.doesNotMatch(html,/<script>|aria-busy="true"/);
});
test('retry calls the loader reset and restores the child without a page reload', () => {
  let retries = 0;
  const boundary = new ViewLoadBoundary({ name: 'News', children: 'normal', onRetry() { retries++; } });
  boundary.state = { failed: true };
  boundary.setState = update => { boundary.state = { ...boundary.state, ...update }; };
  const failure = boundary.render();
  failure.props.children[1].props.onClick();
  assert.equal(retries, 1);
  assert.equal(boundary.render(), 'normal');
});
