import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require=createRequire(import.meta.url);
const pollingModule={exports:{}};
new Function('module','exports',ts.transpileModule(readFileSync(new URL('../src/lib/workPolling.ts',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText)(pollingModule,pollingModule.exports);
const code=ts.transpileModule(readFileSync(new URL('../src/components/AgentWorkspace.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const tick=()=>new Promise(done=>setImmediate(done));
function harness(overrides={},props={}) {
  const state=[],effects=[],callbacks=[];let cursor=0;
  const hooks={useState(initial){const i=cursor++;if(!(i in state))state[i]=initial;return[state[i],value=>{state[i]=typeof value==='function'?value(state[i]):value;}];},useRef(initial){const i=cursor++;if(!(i in state))state[i]={current:initial};return state[i];},useCallback(fn,deps){const i=cursor++;const old=callbacks[i];if(!old||deps.some((value,index)=>value!==old.deps[index]))callbacks[i]={deps,fn};return callbacks[i].fn;},useEffect(callback,deps){const i=cursor++;const old=effects[i];if(!old||deps.some((value,index)=>value!==old.deps[index])){old?.cleanup?.();effects[i]={deps,cleanup:callback()};}}};
  const api={ApiError:Error,listAgentDefinitions:async()=>[{id:'a',name:'A'},{id:'b',name:'B'}],listProjects:async()=>[],listDocuments:async()=>[],listAgentDefinitionRuns:async()=>[],...overrides};
  const module={exports:{}};
  new Function('require','module','exports',code)(name=>name==='react'?hooks:name==='../lib/api'?api:name==='../lib/workPolling'?pollingModule.exports:require(name),module,module.exports);
  return {render(){cursor=0;return module.exports.default({tab:'Runs',onTab(){},...props});},dispose(){effects.forEach(effect=>effect?.cleanup?.());}};
}
function find(tree,predicate){if(!React.isValidElement(tree))return;if(predicate(tree))return tree;for(const child of React.Children.toArray(tree.props.children)){const result=find(child,predicate);if(result)return result;}}
const button=(tree,label)=>find(tree,node=>node.type==='button'&&node.props.children===label);
const select=tree=>find(tree,node=>node.type==='select');
const rows=Array.from({length:25},(_,i)=>({id:`run-${i}`,goal:`Goal ${i}`,status:'completed'}));

test('successful deletion stays removed when the catalog refresh fails',async()=>{
  const descriptor=Object.getOwnPropertyDescriptor(globalThis,'window');
  Object.defineProperty(globalThis,'window',{configurable:true,value:{confirm:()=>true}});
  let loads=0,deletes=0;
  const agent={id:'a',name:'Analyst',instructions:'Cite sources',tools:[],knowledge_document_ids:[],enabled:true};
  const h=harness({listAgentDefinitions:async()=>{if(++loads>1)throw Error('Refresh unavailable');return[agent];},
    deleteAgentDefinition:async()=>{deletes++;}},{tab:'Overview'});
  try {
    h.render();await tick();h.render();await tick();
    button(h.render(),'Delete').props.onClick();await tick();
    const html=renderToStaticMarkup(h.render());
    assert.equal(deletes,1);assert.doesNotMatch(html,/Analyst/);
    assert.match(html,/Refresh unavailable/);assert.equal(button(h.render(),'Delete'),undefined);
  } finally {h.dispose();if(descriptor)Object.defineProperty(globalThis,'window',descriptor);else delete globalThis.window;}
});

test('deletion confirms once per single-flight attempt and failure preserves the agent for retry',async()=>{
  const descriptor=Object.getOwnPropertyDescriptor(globalThis,'window');
  let calls=0,confirmations=0,reject;
  Object.defineProperty(globalThis,'window',{configurable:true,value:{confirm(){confirmations++;return true;}}});
  const agent={id:'a',name:'Analyst',instructions:'Cite sources',tools:[],knowledge_document_ids:[],enabled:true};
  const h=harness({listAgentDefinitions:async()=>[agent],deleteAgentDefinition:()=>{
    calls++;return new Promise((resolve,fail)=>{reject=fail;});
  }},{tab:'Overview'});
  try {
    h.render();await tick();h.render();await tick();
    const action=button(h.render(),'Delete').props.onClick;
    action();action();assert.equal(calls,1);assert.equal(confirmations,1);
    reject(Error('Delete unavailable'));await tick();
    const html=renderToStaticMarkup(h.render());
    assert.match(html,/Analyst/);assert.match(html,/Delete unavailable/);
    button(h.render(),'Delete').props.onClick();assert.equal(calls,2);assert.equal(confirmations,2);
    reject(Error('Retry unavailable'));await tick();
  } finally {h.dispose();if(descriptor)Object.defineProperty(globalThis,'window',descriptor);else delete globalThis.window;}
});

test('failed catalog load has an explicit retry and late replies after disposal are ignored',async()=>{
  let calls=0,finish;
  const h=harness({listAgentDefinitions:async()=>{
    if(++calls===1)throw Error('Catalog unavailable');
    return new Promise(resolve=>{finish=resolve;});
  }});
  h.render();await tick();
  assert.match(renderToStaticMarkup(h.render()),/Catalog unavailable/);
  button(h.render(),'Retry agent catalog').props.onClick();await tick();
  assert.equal(calls,2);h.dispose();
  finish([{id:'late',name:'Late agent'}]);await tick();
  const html=renderToStaticMarkup(h.render());
  assert.doesNotMatch(html,/Late agent/);assert.match(html,/Catalog unavailable/);
});

test('agent creation is single-flight and a rejected save retains its draft for retry',async()=>{
  let reject,calls=0;
  const h=harness({createAgentDefinition:()=>{calls++;return new Promise((resolve,fail)=>{reject=fail;});}},{tab:'Builder'});
  h.render();await tick();h.render();await tick();
  const name=()=>find(h.render(),node=>node.type==='input'&&node.props.placeholder==='Investment research analyst');
  name().props.onChange({target:{value:'Analyst'}});
  find(h.render(),node=>node.type==='textarea').props.onChange({target:{value:'Require sources'}});
  const action=button(h.render(),'Save agent').props.onClick;
  action();action();assert.equal(calls,1);
  reject(Error('Save unavailable'));await tick();
  assert.equal(name().props.value,'Analyst');
  assert.match(renderToStaticMarkup(h.render()),/Save unavailable/);
  button(h.render(),'Save agent').props.onClick();assert.equal(calls,2);
  reject(Error('Still unavailable'));await tick();h.dispose();
});

test('successful delayed save preserves a newer builder draft including edit-away and back',async()=>{
  let finish;const tabs=[];
  const h=harness({createAgentDefinition:()=>new Promise(resolve=>{finish=resolve;})},{tab:'Builder',onTab:tab=>tabs.push(tab)});
  try {
    h.render();await tick();h.render();await tick();
    const name=()=>find(h.render(),node=>node.type==='input'&&node.props.placeholder==='Investment research analyst');
    name().props.onChange({target:{value:'Analyst'}});
    find(h.render(),node=>node.type==='textarea').props.onChange({target:{value:'Require sources'}});
    button(h.render(),'Save agent').props.onClick();
    name().props.onChange({target:{value:'New draft'}});
    name().props.onChange({target:{value:'Analyst'}});
    finish({id:'saved'});await tick();
    assert.equal(name().props.value,'Analyst');
    assert.equal(find(h.render(),node=>node.type==='textarea').props.value,'Require sources');
    assert.deepEqual(tabs,[]);
  } finally {h.dispose();}
});

function pollingClock() {
  const keys=['window','document','navigator'];
  const descriptors=Object.fromEntries(keys.map(key=>[key,Object.getOwnPropertyDescriptor(globalThis,key)]));
  const timers=new Map();let id=0;
  const connection={onLine:true};
  Object.defineProperty(globalThis,'document',{configurable:true,value:{visibilityState:'visible'}});
  Object.defineProperty(globalThis,'navigator',{configurable:true,value:connection});
  Object.defineProperty(globalThis,'window',{configurable:true,value:{
    setTimeout(callback,delay){assert.equal(delay,10000);timers.set(++id,callback);return id;},
    clearTimeout(handle){timers.delete(handle);},
  }});
  return {connection,timers,async fire(){
    assert.equal(timers.size,1);
    const [handle,callback]=timers.entries().next().value;
    timers.delete(handle);callback();await tick();
  },restore(){for(const key of keys){if(descriptors[key])Object.defineProperty(globalThis,key,descriptors[key]);else delete globalThis[key];}}};
}

test('offline history skips requests and refreshes persisted state after reconnecting',async()=>{
  const clock=pollingClock();let calls=0;
  const h=harness({listAgentDefinitionRuns:async()=>{calls++;return [{id:'work',goal:'Offline job',status:calls===1?'running':'completed'}];}});
  try {
    h.render();await tick();h.render();await tick();h.render();
    clock.connection.onLine=false;await clock.fire();
    assert.equal(calls,1);assert.match(renderToStaticMarkup(h.render()),/running/);
    clock.connection.onLine=true;await clock.fire();
    assert.equal(calls,2);assert.match(renderToStaticMarkup(h.render()),/completed/);
    assert.equal(clock.timers.size,0);
  } finally {h.dispose();clock.restore();}
});

test('failed polling retains the last known run and explicit retry reloads the same page',async()=>{
  const clock=pollingClock();const calls=[];
  const h=harness({listAgentDefinitionRuns:async(id,options)=>{
    calls.push([id,options]);if(calls.length===2)throw Error('Refresh unavailable');
    return [{id:'work',goal:'Retained job',status:calls.length===1?'running':'completed'}];
  }});
  try {
    h.render();await tick();h.render();await tick();h.render();await clock.fire();
    const tree=h.render();const html=renderToStaticMarkup(tree);
    assert.match(html,/Refresh unavailable/);assert.match(html,/Retained job/);assert.match(html,/running/);
    assert.equal(clock.timers.size,0);
    button(tree,'Retry history').props.onClick();h.render();await tick();
    assert.match(renderToStaticMarkup(h.render()),/completed/);
    assert.doesNotMatch(renderToStaticMarkup(h.render()),/Refresh unavailable/);
    assert.deepEqual(calls,Array.from({length:3},()=>['a',{limit:25,offset:0}]));
  } finally {h.dispose();clock.restore();}
});

test('a delayed poll cannot publish old agent rows after switching agents',async()=>{
  const clock=pollingClock();let calls=0,finish;
  const h=harness({listAgentDefinitionRuns:async id=>{
    if(id==='b')return [{id:'b-run',goal:'Current B evidence',status:'completed'}];
    if(++calls===1)return [{id:'a-run',goal:'A running job',status:'running'}];
    return new Promise(resolve=>{finish=resolve;});
  }});
  try {
    h.render();await tick();h.render();await tick();h.render();await clock.fire();
    assert.equal(calls,2);
    select(h.render()).props.onChange({target:{value:'b'}});h.render();await tick();h.render();
    finish([{id:'a-run',goal:'Stale poll evidence',status:'completed'}]);await tick();
    const html=renderToStaticMarkup(h.render());
    assert.match(html,/Current B evidence/);assert.doesNotMatch(html,/Stale poll evidence/);
    assert.equal(clock.timers.size,0);
  } finally {h.dispose();clock.restore();}
});

test('starting admission invalidates an outstanding poll before React rerenders',async()=>{
  const clock=pollingClock();let calls=0,finishPoll,finishAdmission;
  const h=harness({
    listAgentDefinitionRuns:async()=>++calls===1?[{id:'work',goal:'Observed job',status:'running'}]
      :new Promise(resolve=>{finishPoll=resolve;}),
    runAgentDefinition:()=>new Promise(resolve=>{finishAdmission=resolve;}),
  });
  try {
    h.render();await tick();h.render();await tick();h.render();await clock.fire();
    find(h.render(),node=>node.type==='textarea').props.onChange({target:{value:'New goal'}});
    button(h.render(),'Run saved agent').props.onClick();
    // Resolve the earlier read without a busy-state render/effect cleanup.
    finishPoll([{id:'stale',goal:'Superseded snapshot',status:'completed'}]);await tick();
    const html=renderToStaticMarkup(h.render());
    assert.match(html,/Observed job/);assert.doesNotMatch(html,/Superseded snapshot/);
    finishAdmission({id:'new-work'});await tick();
  } finally {h.dispose();clock.restore();}
});

test('active history polls persisted state and stops after completion while hidden tabs make no requests',async()=>{
  const descriptors=Object.fromEntries(['window','document','navigator'].map(key=>[key,Object.getOwnPropertyDescriptor(globalThis,key)]));
  const timers=new Map();let timerId=0,calls=0;
  const document={visibilityState:'visible'};
  Object.defineProperty(globalThis,'document',{configurable:true,value:document});
  Object.defineProperty(globalThis,'navigator',{configurable:true,value:{onLine:true}});
  Object.defineProperty(globalThis,'window',{configurable:true,value:{
    setTimeout(callback,delay){assert.equal(delay,10000);timers.set(++timerId,callback);return timerId;},
    clearTimeout(id){timers.delete(id);},
  }});
  const h=harness({listAgentDefinitionRuns:async()=>{calls++;return [{id:'work',work_job_id:'work',goal:'Research',status:calls===1?'running':'completed'}];}});
  const fire=async()=>{const [id,callback]=timers.entries().next().value;timers.delete(id);callback();await tick();};
  try {
    h.render();await tick();h.render();await tick();h.render();
    assert.equal(timers.size,1);
    document.visibilityState='hidden';await fire();assert.equal(calls,1);
    document.visibilityState='visible';await fire();
    assert.equal(calls,2);assert.match(renderToStaticMarkup(h.render()),/completed/);
    assert.equal(timers.size,0);
  } finally {
    h.dispose();
    for(const key of ['window','document','navigator']){
      if(descriptors[key])Object.defineProperty(globalThis,key,descriptors[key]);else delete globalThis[key];
    }
  }
});

test('delayed admission preserves a newer goal draft even when its text matches the submitted goal',async()=>{
  let finish;
  const h=harness({runAgentDefinition:()=>new Promise(resolve=>{finish=resolve;})});
  h.render();await tick();h.render();await tick();
  const goal=()=>find(h.render(),node=>node.type==='textarea');
  goal().props.onChange({target:{value:'First goal'}});
  button(h.render(),'Run saved agent').props.onClick();
  goal().props.onChange({target:{value:'Replacement goal'}});
  goal().props.onChange({target:{value:'First goal'}});
  finish({id:'admitted'});await tick();h.render();await tick();
  assert.equal(goal().props.value,'First goal');
  h.dispose();
});

test('canonical history hands off the Work job identity without treating legacy rows as Work',async()=>{
  const opened=[];
  const h=harness({listAgentDefinitionRuns:async()=>[
    {id:'projected-task',work_job_id:'durable-work',goal:'Verified research',status:'queued'},
    {id:'legacy',goal:'Retained history',status:'completed'},
  ]},{onOpenRun:id=>opened.push(id)});
  h.render();await tick();h.render();await tick();
  const tree=h.render();
  const action=button(tree,'View Work run');
  assert.equal(action.props['aria-label'],'Open Work details for Verified research');
  action.props.onClick();assert.deepEqual(opened,['durable-work']);
  const html=renderToStaticMarkup(tree);
  assert.equal(html.match(/View Work run/g)?.length,1);
  assert.match(html,/Retained history/);
  h.dispose();
});

test('history without a host handoff does not render a dead Work button',async()=>{
  const h=harness({listAgentDefinitionRuns:async()=>[
    {id:'work',work_job_id:'work',goal:'Queued research',status:'queued'},
  ]});
  h.render();await tick();h.render();await tick();
  assert.equal(button(h.render(),'View Work run'),undefined);
  h.dispose();
});

test('history requests bounded pages and retry preserves failed offset',async()=>{
  const calls=[];let fail=true;
  const h=harness({listAgentDefinitionRuns:async(id,options)=>{calls.push([id,options]);if(options.offset===25&&fail)throw Error('History unavailable');return options.offset?[]:rows;}});
  h.render();await tick();h.render();await tick();
  button(h.render(),'Older runs').props.onClick();h.render();await tick();
  assert.match(renderToStaticMarkup(h.render()),/History unavailable/);
  fail=false;button(h.render(),'Retry history').props.onClick();h.render();await tick();
  assert.deepEqual(calls.map(call=>call[1]),[{limit:25,offset:0},{limit:25,offset:25},{limit:25,offset:25}]);
  assert.match(renderToStaticMarkup(h.render()),/No runs on this history page/);
  assert.equal(button(h.render(),'Older runs').props.disabled,true);
  h.dispose();
});

test('rapid repeated run admissions are single-flight before rerender',async()=>{
  let finish,calls=0;
  const h=harness({runAgentDefinition:()=>{calls++;return new Promise(resolve=>{finish=resolve;});}});
  h.render();await tick();h.render();await tick();
  find(h.render(),node=>node.type==='textarea').props.onChange({target:{value:'One goal'}});
  const action=button(h.render(),'Run saved agent').props.onClick;
  action();action();assert.equal(calls,1);
  finish({id:'one-run'});await tick();h.render();await tick();
  find(h.render(),node=>node.type==='textarea').props.onChange({target:{value:'Next goal'}});
  button(h.render(),'Run saved agent').props.onClick();assert.equal(calls,2);
  finish({id:'next-run'});await tick();h.dispose();
});

test('agent switching fences history and delayed run admission publication',async()=>{
  let oldHistory,finishRun;
  const h=harness({listAgentDefinitionRuns:id=>id==='a'?new Promise(resolve=>{oldHistory=resolve;}):Promise.resolve([{id:'b-run',goal:'B evidence',status:'completed'}]),runAgentDefinition:()=>new Promise(resolve=>{finishRun=resolve;})});
  h.render();await tick();h.render();
  find(h.render(),node=>node.type==='textarea').props.onChange({target:{value:'A goal'}});
  const pending=button(h.render(),'Run saved agent').props.onClick();
  select(h.render()).props.onChange({target:{value:'b'}});h.render();await tick();
  oldHistory([{id:'a-run',goal:'Stale A evidence',status:'completed'}]);finishRun({id:'new-a-run'});await pending;await tick();
  const html=renderToStaticMarkup(h.render());
  assert.match(html,/B evidence/);assert.doesNotMatch(html,/Stale A evidence/);assert.match(html,/A goal/);
  h.dispose();
});

test('approval is single-flight and a stale failure cannot overwrite another agent view',async()=>{
  let reject,calls=0;
  const h=harness({
    listAgentDefinitionRuns:async id=>[{id:`${id}-run`,goal:`${id} evidence`,status:id==='a'?'awaiting_approval':'completed'}],
    approveTask:()=>{calls++;return new Promise((resolve,fail)=>{reject=fail;});},
  });
  h.render();await tick();h.render();await tick();
  const action=button(h.render(),'Approve run').props.onClick;
  action();action();assert.equal(calls,1);
  select(h.render()).props.onChange({target:{value:'b'}});h.render();await tick();
  reject(Error('Stale approval failure'));await tick();
  const html=renderToStaticMarkup(h.render());
  assert.match(html,/b evidence/);assert.doesNotMatch(html,/Stale approval failure/);
  h.dispose();
});
