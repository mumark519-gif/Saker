import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
const require = createRequire(import.meta.url);
const load = (path, imports = require) => {
  const module = { exports: {} };
  const source = readFileSync(new URL(path, import.meta.url), 'utf8');
  const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
  new Function('require', 'module', 'exports', code)(imports, module, module.exports);
  return module.exports;
};
const helpers = load('../src/lib/workDecision.ts');
const Review = load('../src/components/WorkActionReview.tsx', name => name === '../lib/workDecision' ? helpers : require(name)).default;
const render = (step, decision = {}) => renderToStaticMarkup(React.createElement(Review, {
  step: { title: 'Reviewed update', kind: 'action', risk_level: 2, ...step },
  decision: { risk_level: 2, scope_hash: 'exact-full-scope', ...decision },
}));
test('external review shows destination, material content, risk, full scope and honest impact', () => {
  const html = render({ capability: 'github.create_issue', input: { connector: 'github', operation: 'create_issue', parameters: { repository: 'owner/repo', title: '<unsafe>', body: 'Exact submitted content' } } });
  assert.match(html, /GitHub repository: owner\/repo/);
  assert.match(html, /Exact submitted content/);
  assert.match(html, /&lt;unsafe&gt;/);
  assert.match(html, /exact-full-scope/);
  assert.match(html, /not proof of completion/);
  assert.doesNotMatch(html, /<button|<a /);
});
test('browser destinations remain inert text and missing destinations are disclosed', () => {
  assert.match(render({ capability: 'browser.click', input: { target_url: 'https://example.com/checkout' } }), /https:\/\/example.com\/checkout/);
  assert.match(render({ capability: null, input: {} }), /Not specified in the persisted action/);
  assert.match(render({ capability: null }), /Capability not specified/);
});
test('code and destructive reviews disclose distinct impact without altering approval authority', () => {
  const code = render({ kind: 'code_apply', capability: 'code', input: { proposal_id: 'proposal-1', base_revision: 'base-1', changes: [{ path: 'app.ts', after: 'fixed' }] } });
  assert.match(code, /Applies the persisted code proposal/);
  assert.match(code, /base-1/);
  assert.match(code, /app.ts/);
  const destructive = render({}, { risk_level: 3, requires_second_confirmation: true });
  assert.match(destructive, /separate destructive-action confirmation required/);
  assert.match(destructive, /reversal is not guaranteed/);
  assert.doesNotMatch(destructive, /<button/);
});
