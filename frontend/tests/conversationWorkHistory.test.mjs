import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require=createRequire(import.meta.url);
const code=ts.transpileModule(readFileSync(new URL('../src/components/ConversationWorkHistory.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const tick=()=>new Promise(done=>setImmediate(done));
const pollingModule={exports:{}};
new Function('module','exports',ts.transpileModule(readFileSync(new URL('../src/lib/workPolling.ts',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText)(pollingModule,pollingModule.exports);
function harness(api,details=async id=>job(id)){
  const state=[],effects=[];let cursor=0;const opened=[];
  const timers=new Map();let timerId=0;
  const document={hidden:false},navigator={onLine:true};
  const window={setTimeout(callback){const id=++timerId;timers.set(id,callback);return id;},clearTimeout(id){timers.delete(id);}};
  const hooks={useState(initial){const i=cursor++;if(!(i in state))state[i]=initial;return[state[i],value=>{state[i]=typeof value==='function'?value(state[i]):value;}];},useRef(initial){const i=cursor++;if(!(i in state))state[i]={current:initial};return state[i];},useEffect(callback,deps){const i=cursor++;const old=effects[i];if(!old||deps.some((value,index)=>value!==old.deps[index])){old?.cleanup?.();effects[i]={deps,cleanup:callback()};}}};
  const module={exports:{}};
  new Function('require','module','exports','window','document','navigator',code)(name=>name==='react'?hooks:name==='../lib/api'?{listConversationWork:api,getWorkJob:details}:name==='../lib/workPolling'?pollingModule.exports:require(name),module,module.exports,window,document,navigator);
  return {opened,timers,document,navigator,poll(){const [id,callback]=timers.entries().next().value||[];if(callback){timers.delete(id);callback();}},render(overrides={}){cursor=0;return module.exports.default({chatId:7,privateMode:false,newRun:null,onOpen:id=>opened.push(id),...overrides});},dispose(){effects.forEach(effect=>effect?.cleanup?.());}};
}
function find(tree,predicate){if(!React.isValidElement(tree))return;if(predicate(tree))return tree;for(const child of React.Children.toArray(tree.props.children)){const found=find(child,predicate);if(found)return found;}}
const button=(tree,label)=>find(tree,node=>node.type==='button'&&node.props.children===label);
const job=id=>({id,title:'Saved task',goal:'Source-aware report',status:'pending',proof_available:false});

test('conversation history loads exact persisted runs, paginates and opens without execution claims',async()=>{
  const calls=[];
  const h=harness(async(id,offset=0)=>{calls.push([id,offset]);return {jobs:[job(`run-${offset}`)],has_more:offset===0,next_offset:offset===0?5:null};});
  h.render();await tick();
  const tree=h.render();
  assert.deepEqual(calls,[[7,0]]);
  assert.match(renderToStaticMarkup(tree),/pending/);
  assert.doesNotMatch(renderToStaticMarkup(tree),/verified|completed/i);
  find(tree,node=>node.props.className==='conversation-work-row').props.onClick();
  assert.deepEqual(h.opened,['run-0']);
  await button(tree,'Load more Work tasks').props.onClick();
  assert.deepEqual(calls,[[7,0],[7,5]]);
  assert.match(renderToStaticMarkup(h.render()),/Work tasks from this conversation/);
  assert.equal(button(h.render(),'Load more Work tasks'),undefined);
});

test('private mode never fetches stored history and old responses cannot populate another chat',async()=>{
  const pending=[];
  const h=harness((id)=>new Promise(resolve=>pending.push({id,resolve})));
  assert.equal(h.render({privateMode:true}),null);assert.equal(pending.length,0);
  h.render();h.render({chatId:8});
  pending[0].resolve({jobs:[job('old-secret-run')],next_offset:null});await tick();
  assert.doesNotMatch(renderToStaticMarkup(h.render({chatId:8})),/Saved task/);
  pending[1].resolve({jobs:[job('new-run')],next_offset:null});await tick();
  find(h.render({chatId:8}),node=>node.props.className==='conversation-work-row').props.onClick();
  assert.deepEqual(h.opened,['new-run']);
});

test('older-page failure retries its exact offset and repeated load-more is single-flight',async()=>{
  const calls=[];let fail;
  const h=harness((id,offset=0)=>{calls.push(offset);return offset===0?Promise.resolve({jobs:[job('first')],next_offset:5}):new Promise((_,reject)=>{fail=reject;});});
  h.render();await tick();
  const load=button(h.render(),'Load more Work tasks').props.onClick;
  load();load();assert.deepEqual(calls,[0,5]);
  fail(Error('Provider unavailable'));await tick();
  assert.match(renderToStaticMarkup(h.render()),/Provider unavailable/);
  button(h.render(),'Retry').props.onClick();assert.deepEqual(calls,[0,5,5]);
  h.dispose();fail(Error('Late failure'));await tick();
});

test('persisted running state refreshes to completion and updates the scoped composer signal',async()=>{
  const states=[],reads=[];const notify=state=>states.push(state);
  const h=harness(async()=>({jobs:[{...job('run'),status:'running'}],next_offset:null}),async id=>{reads.push(id);return {...job(id),status:'completed',proof_available:true};});
  h.render({onRunningChange:notify});await tick();h.render({onRunningChange:notify});
  assert.deepEqual(states.at(-1),{chatId:7,active:true});
  h.poll();await tick();const tree=h.render({onRunningChange:notify});
  assert.deepEqual(reads,['run']);assert.match(renderToStaticMarkup(tree),/completed/);
  assert.deepEqual(states.at(-1),{chatId:7,active:false});assert.equal(h.timers.size,0);
  h.dispose();
});

test('refresh is single-flight, bounded, skips hidden/offline tabs and retains partial observations',async()=>{
  const reads=[];let release;
  const h=harness(async()=>({jobs:Array.from({length:7},(_,i)=>job(`run-${i}`)),next_offset:null}),id=>{reads.push(id);return id==='run-0'?new Promise(resolve=>{release=resolve;}):id==='run-1'?Promise.reject(Error('Refresh unavailable')):Promise.resolve({...job(id),status:'completed'});});
  h.render();await tick();h.render();
  h.document.hidden=true;h.poll();await tick();assert.equal(reads.length,0);
  h.document.hidden=false;h.navigator.onLine=false;h.poll();await tick();assert.equal(reads.length,0);
  h.navigator.onLine=true;h.poll();await tick();assert.equal(reads.length,5);assert.equal(h.timers.size,0);
  release({...job('run-0'),status:'completed'});await tick();
  const markup=renderToStaticMarkup(h.render());assert.match(markup,/Refresh unavailable/);assert.match(markup,/completed/);assert.match(markup,/pending/);
  h.dispose();assert.equal(h.timers.size,0);
});

test('late poll results cannot reveal a previous conversation in private mode',async()=>{
  let release;const states=[];const notify=state=>states.push(state);
  const h=harness(async()=>({jobs:[{...job('secret'),status:'running'}],next_offset:null}),()=>new Promise(resolve=>{release=resolve;}));
  h.render({onRunningChange:notify});await tick();h.render({onRunningChange:notify});h.poll();
  assert.equal(h.render({privateMode:true,onRunningChange:notify}),null);
  release({...job('secret'),status:'completed'});await tick();
  assert.equal(h.render({privateMode:true,onRunningChange:notify}),null);
  assert.deepEqual(states.at(-1),{chatId:7,active:false});assert.equal(h.timers.size,0);h.dispose();
});

test('round-robin refresh reaches older loaded runs and observes approval-to-running transitions',async()=>{
  const reads=[],states=[];const notify=state=>states.push(state);
  let executing=false;
  const h=harness(async()=>({jobs:Array.from({length:7},(_,i)=>job(`run-${i}`)),next_offset:null}),async id=>{
    reads.push(id);return {...job(id),status:executing&&id==='run-6'?'running':'waiting_approval'};
  });
  h.render({onRunningChange:notify});await tick();h.render({onRunningChange:notify});
  h.poll();await tick();h.render({onRunningChange:notify});
  assert.equal(reads.length,5);assert.deepEqual(states.at(-1),{chatId:7,active:false});
  executing=true;h.poll();await tick();const tree=h.render({onRunningChange:notify});
  assert.equal(reads.length,10);assert.ok(reads.includes('run-5'));assert.ok(reads.includes('run-6'));
  assert.match(renderToStaticMarkup(tree),/running/);
  assert.deepEqual(states.at(-1),{chatId:7,active:true});h.dispose();
});
