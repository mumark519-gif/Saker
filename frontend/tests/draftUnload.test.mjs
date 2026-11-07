import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

const source = readFileSync(new URL('../src/lib/draftUnload.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
const module = { exports: {} };
new Function('module', 'exports', compiled)(module, module.exports);

test('dirty draft registers a browser warning and cleanup removes the exact listener', () => {
  const calls = [];
  const target = {
    addEventListener: (...args) => calls.push(['add', ...args]),
    removeEventListener: (...args) => calls.push(['remove', ...args]),
  };
  const cleanup = module.exports.protectDraftUnload(target);
  assert.equal(calls[0][1], 'beforeunload');
  let prevented = false;
  const event = { preventDefault() { prevented = true; }, returnValue: undefined };
  calls[0][2](event);
  assert.equal(prevented, true);
  assert.equal(event.returnValue, '');
  cleanup();
  assert.equal(calls[1][1], 'beforeunload');
  assert.equal(calls[1][2], calls[0][2]);
});
