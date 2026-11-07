import test from 'node:test';
import assert from 'node:assert/strict';
import {recoverPartialResponse} from '../src/lib/chatRecovery.ts';
test('interrupted output preserves exact observed content and route without completion claims',()=>{
  const route={provider:'test',model:'test-model'};
  const message=recoverPartialResponse('```python\nprint(', 'interrupted',route,null);
  assert.equal(message.message,'```python\nprint(');assert.equal(message.response_state,'interrupted');assert.deepEqual(message.routing,route);
});
test('cancelled output is distinct from a complete answer',()=>{
  assert.equal(recoverPartialResponse('partial','stopped',null,null).response_state,'stopped');
});
test('empty failed requests cannot fabricate an assistant answer',()=>{
  assert.equal(recoverPartialResponse('','interrupted',null,null),null);
});
test('observed workflow metadata is retained even before answer text arrives',()=>{
  const run={id:'a'.repeat(32),workflow:'finance.company_analysis',status:'running',primary_symbol:'TEST',comparison_symbols:[]};
  const message=recoverPartialResponse('','stopped',null,run);assert.equal(message.workflow_run,run);assert.equal(message.message,'');assert.equal(message.response_state,'stopped');
});
