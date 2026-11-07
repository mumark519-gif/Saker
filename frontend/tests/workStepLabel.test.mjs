import test from 'node:test';
import assert from 'node:assert/strict';
import { workStepLabel } from '../src/lib/workStepLabel.ts';

test('terminal Run headers never invent a queued or active step', () => {
  for (const status of ['completed','failed','cancelled','needs_attention']) {
    assert.equal(workStepLabel({status,current_step_id:null,steps:[]}), 'No active step');
    assert.equal(workStepLabel({status,current_step_id:'stale',steps:[{id:'stale',title:'Old action'}]}), 'No active step');
  }
});
test('current step uses its readable persisted title, not its opaque identifier', () => {
  assert.equal(workStepLabel({status:'running',current_step_id:'step',steps:[{id:'step',title:'Build workbook'}]}), 'Build workbook');
  assert.equal(workStepLabel({status:'running',current_step_id:'missing',steps:[]}), 'Step details unavailable');
});
test('only queued admission states advertise waiting for execution', () => {
  assert.equal(workStepLabel({status:'pending',steps:[]}), 'Awaiting execution');
  assert.equal(workStepLabel({status:'paused',steps:[]}), 'No active step reported');
});
