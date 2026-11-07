import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
const source = readFileSync(new URL('../src/lib/workProofLoad.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText;
const module = {exports:{}};
new Function('module','exports',compiled)(module,module.exports);
const {loadSelectedProof} = module.exports;
const settle = () => new Promise(resolve => setImmediate(resolve));

test('a replaced Run cannot receive the previous slow Proof', async () => {
  let finish;
  const values = [], errors = [];
  const cancel = loadSelectedProof(() => new Promise(resolve => {finish=resolve;}), value => values.push(value), error => errors.push(error));
  await settle();
  cancel();
  loadSelectedProof(async () => ({job_id:'new'}), value => values.push(value), error => errors.push(error));
  finish({job_id:'old'});
  await settle();
  assert.deepEqual(values,[{job_id:'new'}]);
  assert.deepEqual(errors,[]);
});

test('a discarded Proof failure cannot overwrite current Run errors', async () => {
  let fail;
  const errors = [];
  const cancel = loadSelectedProof(() => new Promise((resolve,reject) => {fail=reject;}), () => assert.fail('unexpected proof'), error => errors.push(error));
  await settle(); cancel(); fail(new Error('old run denied')); await settle();
  assert.deepEqual(errors,[]);
  loadSelectedProof(() => {throw new Error('current run denied');}, () => assert.fail('unexpected proof'), error => errors.push(error.message));
  await settle();
  assert.deepEqual(errors,['current run denied']);
});
