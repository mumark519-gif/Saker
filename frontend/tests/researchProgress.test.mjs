import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

const source = readFileSync(new URL('../src/lib/researchProgress.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
const module = { exports: {} };
new Function('module', 'exports', compiled)(module, module.exports);
const { editedResearchQueries, loadResearchSelection, needsResearchRefresh, refreshedResearchSelection } = module.exports;

test('selected Run refresh uses exact identity outside the bounded history page', async () => {
  const selected = {id:'older-run',version:2};
  const updated = {id:'older-run',version:3};
  const next = await loadResearchSelection(selected, async () => [{id:'newer-run'}], async id => {
    assert.equal(id, 'older-run'); return updated;
  });
  assert.equal(next.selected, updated);
  assert.equal(next.runs[0].id, 'newer-run');
});
test('selected refresh denial remains a visible failure and plans need no Run lookup', async () => {
  await assert.rejects(loadResearchSelection({id:'denied'}, async()=>[], async()=>{throw new Error('denied');}), /denied/);
  const plan = {strategy:['search']};
  assert.equal((await loadResearchSelection(plan, async()=>[], async()=>{throw new Error('unexpected lookup');})).selected, plan);
});

test('edited research plan preserves explicit queries and default fallback', () => {
  assert.equal(editedResearchQueries('  '), undefined);
  assert.deepEqual(editedResearchQueries(' primary evidence \n\n opposing evidence '), ['primary evidence', 'opposing evidence']);
  assert.throws(() => editedResearchQueries('same\n same'), /distinct/);
  assert.throws(() => editedResearchQueries('x'.repeat(2001)), /2000/);
  assert.throws(() => editedResearchQueries('1\n2\n3\n4\n5\n6\n7'), /six/);
});

test('only active canonical Research runs require automatic refresh', () => {
  assert.equal(needsResearchRefresh([{ work_job_id: 'run', status: 'queued' }]), true);
  assert.equal(needsResearchRefresh([{ work_job_id: 'run', status: 'running' }]), true);
  for (const status of ['completed', 'cancelled', 'failed', 'blocked', 'paused', 'waiting_for_decision']) {
    assert.equal(needsResearchRefresh([{ work_job_id: 'run', status }]), false);
  }
  assert.equal(needsResearchRefresh([{ status: 'running' }]), false);
  assert.equal(needsResearchRefresh([]), false);
});

test('an active selected Run keeps polling outside the recent history page', async () => {
  const selected = {id:'older',work_job_id:'older',status:'running'};
  assert.equal(needsResearchRefresh([], selected), true);
  assert.equal(needsResearchRefresh([{id:'recent',status:'completed'}], selected), true);
  const next = await loadResearchSelection(selected, async()=>[], async()=>({...selected,status:'completed'}));
  assert.equal(needsResearchRefresh(next.runs, next.selected), false);
  assert.equal(needsResearchRefresh([], {strategy:['search']}), false);
  assert.equal(needsResearchRefresh([], {status:'running'}), false);
});

test('refresh keeps selected report identity and replaces it with server evidence', () => {
  const current = { id: 'research', status: 'queued' };
  const completed = { id: 'research', status: 'completed', report_markdown: 'Source report' };
  assert.equal(refreshedResearchSelection(current, [completed]), completed);
  assert.equal(refreshedResearchSelection(current, [{ id: 'other' }]), current);
  const plan = { strategy: ['search'] };
  assert.equal(refreshedResearchSelection(plan, [completed]), plan);
  assert.equal(refreshedResearchSelection(null, [completed]), null);
});
