import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
const require = createRequire(import.meta.url);
const compiled = ts.transpileModule(readFileSync(new URL('../src/components/WorkRoutineLibrary.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const tick=()=>new Promise(done=>setImmediate(done));
function harness(load,change=async()=>{}) {
  const state=[],cleanups=[]; let cursor=0,mounted=false;
  const hooks={useState(initial){const i=cursor++;if(!(i in state))state[i]=initial;return[state[i],value=>{state[i]=typeof value==='function'?value(state[i]):value;}];},useRef(initial){const i=cursor++;if(!(i in state))state[i]={current:initial};return state[i];},useEffect(callback){if(!mounted)cleanups.push(callback());}};
  const module={exports:{}};
  new Function('require','module','exports',compiled)(name=>name==='react'?hooks:name==='../lib/api'?{listWorkMissionPage:load}:name==='./WorkRoutines'?{default:'routine-view'}:name==='./MissionScheduleEditor'?{default:'schedule-editor'}:require(name),module,module.exports);
  function render(){cursor=0;const tree=module.exports.default({busy:false,onConfigure(){},onOpenRun(){},onState:change});mounted=true;return tree;}
  return{render,state,unmount(){cleanups.forEach(fn=>fn?.());}};
}
function find(tree,predicate){if(!React.isValidElement(tree))return;if(predicate(tree))return tree;for(const child of React.Children.toArray(tree.props.children)){const found=find(child,predicate);if(found)return found;}}
const button=(tree,label)=>find(tree,node=>node.type==='button'&&node.props.children===label);
const view=tree=>find(tree,node=>node.type==='routine-view');
test('Routine discovery continues through empty candidate batches and blocks stale actions after failure',async()=>{
  const calls=[];let fail=false;
  const h=harness(async offset=>{calls.push(offset);if(fail)throw Error('Denied');return{missions:[],offset,limit:25,has_more:true};});
  h.render();await tick();assert.equal(button(h.render(),'Next Routine batch').props.disabled,false);
  button(h.render(),'Next Routine batch').props.onClick();await tick();assert.deepEqual(calls,[0,25]);
  fail=true;button(h.render(),'Refresh Routines').props.onClick();await tick();assert.equal(view(h.render()).props.available,false);
  assert.ok(button(h.render(),'Retry Routines'));
});
test('Routine state changes are single-flight, refresh their page, and disposal suppresses replies',async()=>{
  let done;const changes=[];const loads=[];
  const h=harness(async offset=>{loads.push(offset);return{missions:[],offset,limit:25,has_more:false};},(mission,status)=>{changes.push([mission.id,status]);return new Promise(resolve=>{done=resolve;});});
  h.render();await tick();const change=view(h.render()).props.onState;
  change({id:'exact'},'paused');change({id:'exact'},'paused');assert.equal(changes.length,1);
  assert.equal(view(h.render()).props.busy,true);done();await tick();await tick();assert.deepEqual(loads,[0,0]);assert.equal(view(h.render()).props.busy,false);
  let resolve;const disposed=harness(()=>new Promise(done=>{resolve=done;}));disposed.render();disposed.unmount();resolve({missions:[],offset:0,limit:25,has_more:false});await tick();assert.equal(disposed.state[0],null);
});
test('schedule editor uses the exact Mission snapshot and locks paging until explicitly closed',async()=>{
  const mission={id:'exact-mission',status:'paused',updated_at:'revision',schedule_cron:'0 9 * * *'};
  const h=harness(async()=>({missions:[mission],offset:0,limit:25,has_more:true}));
  h.render();await tick();view(h.render()).props.onEditSchedule(mission);
  const editor=find(h.render(),node=>node.type==='schedule-editor');assert.equal(editor.props.mission,mission);
  assert.equal(button(h.render(),'Next Routine batch').props.disabled,true);
  editor.props.onSaved({...mission,updated_at:'new'});
  assert.equal(view(h.render()).props.missions[0].updated_at,'new');
  editor.props.onClose();assert.equal(button(h.render(),'Next Routine batch').props.disabled,false);
});
