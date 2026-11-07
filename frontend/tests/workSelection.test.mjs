import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
const source = readFileSync(new URL('../src/lib/workSelection.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText;
const module = {exports:{}};
new Function('module','exports',compiled)(module,module.exports);
const {createWorkSelectionGate} = module.exports;
test('initial default load yields to explicit selection without invalidating it', () => {
  const gate = createWorkSelectionGate();
  const initial = gate.capture(); assert.equal(initial(),true);
  const chosen = gate.begin(); assert.equal(initial(),false);
  const refresh = gate.capture(); assert.equal(chosen(),true); assert.equal(refresh(),true);
  gate.invalidate(); assert.equal(refresh(),false); assert.equal(chosen(),false);
});
test('only the latest selection can deliver a response, error or busy settlement', () => {
  const gate = createWorkSelectionGate();
  const first = gate.begin(); assert.equal(first(),true);
  const second = gate.begin(); assert.equal(first(),false); assert.equal(second(),true);
  const third = gate.begin(); assert.equal(second(),false); assert.equal(third(),true);
});
test('unmount invalidation suppresses every pending selection and permits a fresh lifecycle', () => {
  const gate = createWorkSelectionGate(); const pending = gate.begin();
  gate.invalidate(); assert.equal(pending(),false);
  const fresh = gate.begin(); assert.equal(fresh(),true); assert.equal(pending(),false);
});
test('delayed direct and Mission creation cannot override a newer Run selection', async () => {
  for (const kind of ['direct', 'mission']) {
    const gate = createWorkSelectionGate();
    const creationCurrent = gate.begin();
    let finish;
    const response = new Promise(resolve => { finish = resolve; });
    const jobs = [];
    let selected = 'original';
    const creation = response.then(job => {
      jobs.push(job);
      if (creationCurrent()) selected = job;
    });
    const explicitCurrent = gate.begin(); selected = 'chosen';
    finish(kind); await creation;
    assert.deepEqual(jobs, [kind]);
    assert.equal(selected, 'chosen');
    assert.equal(explicitCurrent(), true);
    assert.equal(creationCurrent(), false);
  }
});
