import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require=createRequire(import.meta.url);
function compile(path,loader=require) {
  const source=readFileSync(new URL(path,import.meta.url),'utf8').replaceAll('import.meta','({env:{}})');
  const code=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2020,module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
  const module={exports:{}};new Function('require','module','exports',code)(loader,module,module.exports);return module.exports;
}
const budget=compile('../src/lib/workBudget.ts');
const Controls=compile('../src/components/WorkBudgetControls.tsx',name=>name==='../lib/workBudget'?budget:require(name)).default;
function find(tree,predicate) {if(!React.isValidElement(tree))return;if(predicate(tree))return tree;for(const child of React.Children.toArray(tree.props.children)){const found=find(child,predicate);if(found)return found;}}

test('budget drafts preserve server defaults and serialize only explicit finite limits',()=>{
  assert.equal(budget.parseWorkBudget({}),undefined);
  assert.equal(budget.parseWorkBudget({max_runtime_seconds:'  '}),undefined);
  assert.deepEqual(budget.parseWorkBudget({max_runtime_seconds:' 30.5 ',max_tool_calls:'2',max_total_cost_usd:'0.25'}),{
    max_runtime_seconds:30.5,max_tool_calls:2,max_total_cost_usd:0.25,
  });
  for(const text of ['0','-1','Infinity','NaN','1e309','0x10','true']) assert.throws(()=>budget.parseWorkBudget({max_total_cost_usd:text}),/positive/);
  for(const text of ['1.5','9007199254740992']) assert.throws(()=>budget.parseWorkBudget({max_tool_calls:text}),/whole number/);
});

test('budget controls are scoped, busy-safe and never claim a Mission-wide spend cap',()=>{
  const html=renderToStaticMarkup(React.createElement(Controls,{scope:'Mission budget',draft:{max_model_calls:'1.5'},busy:true,onChange(){}}));
  assert.equal((html.match(/type="number"/g)||[]).length,7);
  assert.match(html,/fieldset disabled/);assert.match(html,/role="alert"/);
  assert.match(html,/not a total Mission spending cap/);assert.match(html,/not verified invoices/);
  assert.match(html,/do not authorize external actions/);assert.doesNotMatch(html,/ max="/);
});

test('budget field changes preserve other explicit limits and can restore a server default',()=>{
  const results=[];
  const tree=Controls({scope:'New Run budget',draft:{max_model_calls:'2',max_tool_calls:'3'},busy:false,onChange:value=>results.push(value)});
  find(tree,node=>node.props['aria-label']==='New Run budget: Model calls').props.onChange({target:{value:''}});
  assert.deepEqual(results,[{max_model_calls:'',max_tool_calls:'3'}]);
  assert.deepEqual(budget.parseWorkBudget(results[0]),{max_tool_calls:3});
});

test('actual API client sends budget overrides for Missions and Runs without changing permissions or defaults',async()=>{
  const requests=[];const previousStorage=globalThis.localStorage,previousFetch=globalThis.fetch;
  globalThis.localStorage={getItem(){return 'fixture-token';}};
  globalThis.fetch=async(url,init)=>{requests.push({url,body:JSON.parse(init.body)});return {ok:true,status:201,json:async()=>({id:'saved'})};};
  try {
    const api=compile('../src/lib/api.ts',()=>({}));
    const limits=budget.parseWorkBudget({max_tool_calls:'2',max_total_cost_usd:'0.25'});
    await api.createWorkMission('hub','Bounded Mission','Inspect',[{type:'run_verified'}],undefined,undefined,'2030-01-01T09:00:00Z',limits,'2030-01-02T09:00:00Z');
    await api.createWorkJob('hub','Inspect','coding_v1',['read_repo'],limits);
    await api.createWorkJob('hub','Default limits');
    await api.createWorkMission('hub','Default Mission','Inspect',[{type:'run_verified'}]);
    await api.configureWorkMissionSchedule({id:'exact mission',updated_at:'revision'},null,null,undefined,'2030-01-02T09:00:00Z');
    await api.configureWorkMissionSchedule({id:'exact mission',updated_at:'revision'},null,null,undefined,null);
    await api.configureWorkMissionSchedule({id:'exact mission',updated_at:'revision'},null,null);
    assert.equal(requests[0].url,'/api/v1/work/missions');assert.deepEqual(requests[0].body.budget,limits);
    assert.equal(requests[0].body.run_once_at,'2030-01-01T09:00:00Z');
    assert.equal(requests[0].body.deadline_at,'2030-01-02T09:00:00Z');
    assert.equal(requests[1].url,'/api/v1/work/jobs');assert.deepEqual(requests[1].body.budget,limits);
    assert.deepEqual(requests[1].body.permissions,['read_repo']);assert.equal(requests[1].body.kind,'coding_v1');
    assert.equal('budget' in requests[2].body,false);assert.deepEqual(requests[2].body.permissions,[]);
    assert.equal('budget' in requests[3].body,false);
    assert.equal('deadline_at' in requests[3].body,false);
    assert.equal(requests[4].url,'/api/v1/work/missions/exact%20mission/schedule');
    assert.equal(requests[4].body.expected_updated_at,'revision');
    assert.equal(requests[4].body.deadline_at,'2030-01-02T09:00:00Z');
    assert.equal(requests[5].body.deadline_at,null);
    assert.equal('deadline_at' in requests[6].body,false);
  } finally {globalThis.localStorage=previousStorage;globalThis.fetch=previousFetch;}
});
