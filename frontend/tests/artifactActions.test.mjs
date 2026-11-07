import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

const source = readFileSync(new URL('../src/lib/artifactActions.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
const module = { exports: {} };
new Function('module', 'exports', compiled)(module, module.exports);
const { createArtifactActionGate } = module.exports;

test('successful actions clear stale errors and settle busy state', async () => {
  const busy = [], errors = [];
  const run = createArtifactActionGate(value => busy.push(value), value => errors.push(value));
  assert.equal(await run(async () => {}), true);
  assert.deepEqual(busy, [true, false]);
  assert.deepEqual(errors, [null]);
});

test('failed export, restore and delete actions surface errors and allow retry', async () => {
  for (const name of ['export', 'restore', 'delete', 'save', 'open']) {
    const busy = [], errors = [];
    const run = createArtifactActionGate(value => busy.push(value), value => errors.push(value));
    assert.equal(await run(async () => { throw new Error(`${name} unavailable`); }), false);
    assert.equal(errors.at(-1), `${name} unavailable`);
    assert.equal(busy.at(-1), false);
    assert.equal(await run(async () => {}), true);
  }
});

test('rapid repeated actions cannot issue duplicate writes', async () => {
  let release, calls = 0;
  const run = createArtifactActionGate(() => {}, () => {});
  const first = run(() => { calls++; return new Promise(resolve => { release = resolve; }); });
  assert.equal(await run(async () => { calls++; }), false);
  assert.equal(calls, 1);
  release();
  assert.equal(await first, true);
  assert.equal(await run(async () => { calls++; }), true);
  assert.equal(calls, 2);
});

test('non-Error failures still provide a user-visible recovery message', async () => {
  const errors = [];
  const run = createArtifactActionGate(() => {}, value => errors.push(value));
  assert.equal(await run(async () => { throw null; }), false);
  assert.match(errors.at(-1), /Please retry/);
});
