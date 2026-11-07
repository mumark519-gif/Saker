import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
const require = createRequire(import.meta.url);
const module = { exports: {} };
const source = readFileSync(new URL('../src/components/WorkProof.tsx', import.meta.url), 'utf8');
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
new Function('require', 'module', 'exports', code)(require, module, module.exports);
const Proof = module.exports.default;
const render = (proof, job = {}) => renderToStaticMarkup(React.createElement(Proof, {
  job: { id: 'run-1', project_id: 'hub-1', goal: 'Objective', status: 'completed', proof_available: true, ...job },
  proof: { job_id: 'run-1', project_id: 'hub-1', status: 'completed', verification: { verified: true }, ...proof },
}));
test('Code model context exposes recorded coverage without inventing full inspection', () => {
  const html = render({model_context:[{action_id:'proposal-1',context:{included_characters:12,omitted_files:8,file_limit:50,character_limit:60000,selected_files:[{path:'<source>.py',included_characters:12,truncated:true}]}}]}, {kind:'coding_v1',status:'failed'});
  assert.match(html,/Coding model context/);assert.match(html,/Omitted files: 8/);
  assert.match(html,/&lt;source&gt;.py/);assert.match(html,/Truncated/);
  assert.match(html,/not whole-project understanding/);assert.doesNotMatch(html,/Verified completion Proof/);
  assert.match(render({}, {kind:'coding_v1'}),/No model-context receipt was recorded/);
  assert.match(render({model_context:[{action_id:'old',context:null}]}, {kind:'coding_v1'}),/Context receipt unavailable/);
  assert.match(render({model_context:[{context:{included_characters:-1,omitted_files:'0'}}]}, {kind:'coding_v1'}),/Selected source characters: Not recorded/);
});
test('mismatched Run or Hub evidence is withheld without leaking its record', () => {
  for (const mismatch of [{ job_id: 'other' }, { project_id: 'other' }]) {
    const html = render({ ...mismatch, secret: 'do-not-render' });
    assert.match(html, /role="alert"/);
    assert.doesNotMatch(html, /do-not-render|Verified completion Proof/);
  }
});
test('bounded context summaries disclose hidden actions and file entries', () => {
  const context = {selected_files:Array.from({length:51},(_,i)=>({path:`source-${i}.py`}))};
  const html = render({model_context:Array.from({length:21},(_,i)=>({action_id:`action-${i}`,context}))}, {kind:'coding_v1'});
  assert.match(html,/Showing the first 20 of 21 recorded actions/);
  assert.match(html,/Showing the first 50 selected files/);
  assert.match(html,/original Proof record/);
});
test('completion needs the backend gate and matching affirmative verification', () => {
  assert.match(render({}), /Verified completion Proof/);
  for (const [proof, job] of [[{}, { proof_available: false }], [{}, { status: 'failed' }], [{ verification: { verified: false } }, {}], [{ status: 'failed' }, {}]]) {
    assert.match(render(proof, job), /completion not verified/);
  }
});
test('steps and Deliverables show exact persisted snapshots and escaped evidence', () => {
  const html = render({ steps: [{ step_id: 'step-1', status: 'completed', observation_ids: ['observation-1'] }], deliverables: [{ kind: 'report', id: 'artifact-1', version: 1 }] }, { steps: [{ id: 'step-1', title: '<Research>' }] });
  assert.match(html, /&lt;Research&gt;/);
  assert.match(html, /observation-1/);
  assert.match(html, /Version 1/);
  assert.match(html, /not later edits/);
  assert.match(html, /Original persisted Proof record/);
});
test('Code failure receipts remain diagnostic and independent final tests are identified', () => {
  const proof = { generated_at: '2026-10-03T12:00:00Z', verification: { status: 'passed', final_test_performed: true, runs: [{ independent_final: true, status: 'passed', exit_code: 0, command: ['pytest'], stdout_ref: 'action-1' }] } };
  const html = render(proof, { kind: 'coding_v1' });
  assert.match(html, /Verified completion Proof/);
  assert.match(html, /Independent final test/);
  assert.match(html, /action-1/);
  assert.match(render({ ...proof, status: 'failed' }, { kind: 'coding_v1', status: 'failed' }), /diagnostic evidence/);
});
