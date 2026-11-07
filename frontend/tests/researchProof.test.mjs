import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/components/ResearchProof.tsx', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
const module = { exports: {} };
new Function('require', 'module', 'exports', compiled)(id => id === '../lib/api' ? {} : require(id), module, module.exports);
const View = module.exports.default;
const render = run => renderToStaticMarkup(React.createElement(View, { run }));

test('legacy reports do not advertise canonical Proof', () => {
  assert.equal(render({}), '');
});
test('missing Proof disables inspection instead of inventing completion', () => {
  const html = render({ work_job_id: 'run', proof_available: false });
  assert.match(html, /disabled="">Inspect Run Proof/);
  assert.match(html, /Completion Proof is not available/);
});
test('persisted available Proof permits inspection', () => {
  const html = render({ work_job_id: 'run', proof_available: true });
  assert.match(html, /Inspect Run Proof/);
  assert.doesNotMatch(html, /disabled|not available/);
});
