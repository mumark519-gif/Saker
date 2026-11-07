import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require=createRequire(import.meta.url);
const scheduleModule={exports:{}};
new Function('module','exports',ts.transpileModule(readFileSync(new URL('../src/lib/routineSchedule.ts',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText)(scheduleModule,scheduleModule.exports);
const code=ts.transpileModule(readFileSync(new URL('../src/components/MissionScheduleEditor.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const mission={id:'exact',title:'Routine',status:'paused',schedule_cron:'0 9 * * *',max_scheduled_runs:3,updated_at:'revision'};
const tick=()=>new Promise(done=>setImmediate(done));
function harness(api){
  const state=[],effects=[];let cursor=0;let guard=null;const saved=[];let closed=0;
  globalThis.window={};
  const hooks={useState(initial){const i=cursor++;if(!(i in state))state[i]=initial;return[state[i],value=>{state[i]=typeof value==='function'?value(state[i]):value;}];},useRef(initial){const i=cursor++;if(!(i in state))state[i]={current:initial};return state[i];},useEffect(callback,deps){const i=cursor++;const old=effects[i];if(!old||deps.some((value,index)=>value!==old.deps[index])){old?.cleanup?.();effects[i]={deps,cleanup:callback()};}}};
  const module={exports:{}};
  new Function('require','module','exports',code)(name=>name==='react'?hooks:name==='../lib/api'?{configureWorkMissionSchedule:api}:name==='../lib/routineSchedule'?scheduleModule.exports:name==='../lib/draftUnload'?{protectDraftUnload:()=>()=>{}}:name==='./ConfirmDialog'?{default:'confirm-dialog'}:require(name),module,module.exports);
  const register=check=>{guard=check;};const onClose=()=>closed++;
  const props={mission,onSaved:item=>saved.push(item),onClose,onRegisterLeaveCheck:register};
  function render(overrides={}){cursor=0;return module.exports.default({...props,...overrides});}
  return{render,saved,get guard(){return guard;},get closed(){return closed;}};
}
function find(tree,predicate){if(!React.isValidElement(tree))return;if(predicate(tree))return tree;for(const child of React.Children.toArray(tree.props.children)){const found=find(child,predicate);if(found)return found;}}
const input=(tree,label)=>find(tree,node=>node.type==='input'&&node.props['aria-label']===label);
const button=(tree,label)=>find(tree,node=>node.type==='button'&&node.props.children===label);
test('paused cron editor associates honest legacy scheduling guidance',()=>{
  const tree=harness(()=>assert.fail('Rendering must not save or execute')).render();
  assert.equal(input(tree,'Routine UTC schedule').props['aria-describedby'],'routine-cron-help');
  const html=renderToStaticMarkup(tree);
  assert.match(html,/id="routine-cron-help"/);
  assert.match(html,/Monday=0 through Sunday=6/);
  assert.match(html,/both day-of-month and weekday to match/);
  assert.match(html,/recurring local timezones are not supported yet/);
});
test('schedule save is exact-revision single-flight and failure preserves the draft',async()=>{
  const calls=[];let reject;
  const h=harness((...args)=>{calls.push(args);return new Promise((resolve,fail)=>{reject=fail;});});
  input(h.render(),'Routine UTC schedule').props.onChange({target:{value:'0 10 * * *'}});
  button(h.render(),'Save paused schedule').props.onClick();button(h.render(),'Saving schedule…').props.onClick();
  assert.equal(calls.length,1);assert.deepEqual(calls[0],[mission,'0 10 * * *',3]);
  reject(Error('Revision changed'));await tick();
  assert.equal(input(h.render(),'Routine UTC schedule').props.value,'0 10 * * *');
  assert.match(renderToStaticMarkup(h.render()),/Revision changed|draft is retained/);
});
test('dirty schedule guard offers keep or discard without silently closing',async()=>{
  const h=harness(async()=>mission);
  input(h.render(),'Routine UTC schedule').props.onChange({target:{value:''}});h.render();
  assert.equal(typeof h.guard,'function');const pending=h.guard();
  const dialog=find(h.render(),node=>node.type==='confirm-dialog');assert.ok(dialog);dialog.props.onCancel();assert.equal(await pending,false);
  button(h.render(),'Close schedule editor').props.onClick();find(h.render(),node=>node.type==='confirm-dialog').props.onConfirm();await tick();assert.equal(h.closed,1);
});
test('accepted schedule remains paused and cancelled editing is disabled',async()=>{
  const h=harness(async()=>({...mission,schedule_cron:'0 10 * * *',updated_at:'new'}));
  input(h.render(),'Routine UTC schedule').props.onChange({target:{value:'0 10 * * *'}});
  button(h.render(),'Save paused schedule').props.onClick();await tick();
  h.render();assert.equal(h.saved[0].updated_at,'new');assert.equal(h.guard,null);
  assert.match(renderToStaticMarkup(h.render()),/Mission remains paused/);
  const cancelled=harness(async()=>mission);assert.equal(find(cancelled.render({mission:{...mission,status:'cancelled'}}),node=>node.type==='fieldset').props.disabled,true);
});

test('one-time schedule requires explicit future timezone and excludes recurrence',async()=>{
  const calls=[];
  const once='2030-01-01T09:00:00+05:00';
  const h=harness(async(...args)=>{calls.push(args);return {...mission,schedule_cron:null,max_scheduled_runs:null,run_once_at:once,updated_at:'new'};});
  input(h.render(),'Routine run once time').props.onChange({target:{value:once}});
  assert.equal(button(h.render(),'Save paused schedule').props.disabled,true);
  input(h.render(),'Routine UTC schedule').props.onChange({target:{value:''}});
  input(h.render(),'Routine run once time').props.onChange({target:{value:'2030-01-01T09:00'}});
  assert.equal(button(h.render(),'Save paused schedule').props.disabled,true);
  input(h.render(),'Routine run once time').props.onChange({target:{value:'2020-01-01T09:00:00Z'}});
  assert.equal(button(h.render(),'Save paused schedule').props.disabled,true);
  input(h.render(),'Routine run once time').props.onChange({target:{value:once}});
  assert.equal(button(h.render(),'Save paused schedule').props.disabled,false);
  button(h.render(),'Save paused schedule').props.onClick();await tick();
  assert.deepEqual(calls[0],[mission,null,null,once]);
  h.render();assert.equal(h.guard,null);assert.equal(h.saved[0].status,'paused');
  input(h.render(),'Routine run once time').props.onChange({target:{value:''}});
  button(h.render(),'Save paused schedule').props.onClick();await tick();
  assert.equal(calls[1][3],null);
});

test('deadline-only revision is guarded, preserves failure draft and can explicitly remove the cutoff',async()=>{
  const calls=[];let fail=true;
  const h=harness(async(...args)=>{calls.push(args);if(fail)throw Error('Revision changed');return {...mission,deadline_at:args[4],updated_at:'new'};});
  input(h.render(),'Routine Mission deadline').props.onChange({target:{value:'2030-01-02T09:00:00Z'}});
  h.render();assert.equal(typeof h.guard,'function');
  button(h.render(),'Save paused schedule').props.onClick();await tick();
  assert.deepEqual(calls[0],[mission,'0 9 * * *',3,null,'2030-01-02T09:00:00Z']);
  assert.equal(input(h.render(),'Routine Mission deadline').props.value,'2030-01-02T09:00:00Z');
  fail=false;button(h.render(),'Save paused schedule').props.onClick();await tick();h.render();
  assert.equal(h.saved[0].status,'paused');assert.equal(h.guard,null);
  input(h.render(),'Routine Mission deadline').props.onChange({target:{value:''}});
  button(h.render(),'Save paused schedule').props.onClick();await tick();
  assert.equal(calls[2][4],null);
});

test('invalid deadlines and a one-time Run at the cutoff cannot save',()=>{
  const h=harness(()=>assert.fail('Invalid deadline must not submit'));
  input(h.render(),'Routine UTC schedule').props.onChange({target:{value:''}});
  input(h.render(),'Routine run once time').props.onChange({target:{value:'2030-01-02T09:00:00Z'}});
  for(const deadline of ['2030-01-02T09:00','2020-01-01T00:00:00Z','2030-01-02T09:00:00Z']){
    input(h.render(),'Routine Mission deadline').props.onChange({target:{value:deadline}});
    assert.equal(button(h.render(),'Save paused schedule').props.disabled,true);
  }
});
