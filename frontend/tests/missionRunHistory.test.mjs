import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require=createRequire(import.meta.url);
const code=ts.transpileModule(readFileSync(new URL('../src/components/MissionRunHistory.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const tick=()=>new Promise(done=>setImmediate(done));
function harness(api){
  const state=[],effects=[];let cursor=0;const opened=[];
  const hooks={useState(initial){const i=cursor++;if(!(i in state))state[i]=initial;return[state[i],value=>{state[i]=typeof value==='function'?value(state[i]):value;}];},useRef(initial){const i=cursor++;if(!(i in state))state[i]={current:initial};return state[i];},useEffect(callback,deps){const i=cursor++;const old=effects[i];if(!old||deps.some((value,index)=>value!==old.deps[index])){old?.cleanup?.();effects[i]={deps,cleanup:callback()};}}};
  const module={exports:{}};
  new Function('require','module','exports',code)(name=>name==='react'?hooks:name==='../lib/api'?{listWorkMissionRunPage:api}:require(name),module,module.exports);
  return {opened,render(overrides={}){cursor=0;return module.exports.default({missionId:'mission',busy:false,onOpenRun:id=>opened.push(id),...overrides});},dispose(){effects.forEach(effect=>effect?.cleanup?.());}};
}
function find(tree,predicate){if(!React.isValidElement(tree))return;if(predicate(tree))return tree;for(const child of React.Children.toArray(tree.props.children)){const found=find(child,predicate);if(found)return found;}}
const button=(tree,label)=>find(tree,node=>node.type==='button'&&node.props.children===label);
test('history paginates and opens exact persisted Run without inventing Proof',async()=>{
  const calls=[];
  const h=harness(async(id,offset)=>{calls.push([id,offset]);return {offset,limit:25,has_more:offset===0,runs:[{job:{id:`run-${offset}`,title:'Observed Run',status:'pending',proof_available:false},evaluation:{status:'pending'}}]};});
  button(h.render(),'Browse Run history').props.onClick();await tick();
  assert.deepEqual(calls,[['mission',0]]);
  assert.match(renderToStaticMarkup(h.render()),/No completion Proof available/);
  find(h.render(),node=>node.type==='button'&&React.isValidElement(node.props.children?.[0])).props.onClick();
  assert.deepEqual(h.opened,['run-0']);
  button(h.render(),'Older Runs').props.onClick();await tick();
  assert.deepEqual(calls,[['mission',0],['mission',25]]);
  assert.equal(button(h.render(),'Older Runs').props.disabled,true);
  button(h.render(),'Newer Runs').props.onClick();await tick();
  assert.equal(calls.at(-1)[1],0);
});
test('history is single-flight, retryable and ignores post-unmount completion',async()=>{
  let reject,resolve;let calls=0;
  const h=harness(()=>{calls++;return new Promise((ok,fail)=>{resolve=ok;reject=fail;});});
  const launch=button(h.render(),'Browse Run history').props.onClick;
  launch();launch();assert.equal(calls,1);
  reject(Error('Unavailable'));await tick();
  assert.match(renderToStaticMarkup(h.render()),/Unavailable/);
  button(h.render(),'Retry history').props.onClick();
  assert.equal(calls,2);
  h.dispose();resolve({offset:0,limit:25,has_more:false,runs:[]});await tick();
  assert.doesNotMatch(renderToStaticMarkup(h.render()),/No Runs on this history page/);
});

test('retry preserves the failed older-page offset rather than returning to the previous page',async()=>{
  const calls=[];let fail=true;
  const h=harness(async(id,offset)=>{
    calls.push(offset);
    if(offset===25&&fail) throw Error('Older page unavailable');
    return {offset,limit:25,has_more:offset===0,runs:[]};
  });
  button(h.render(),'Browse Run history').props.onClick();await tick();
  button(h.render(),'Older Runs').props.onClick();await tick();
  fail=false;button(h.render(),'Retry history').props.onClick();await tick();
  assert.deepEqual(calls,[0,25,25]);
  assert.equal(button(h.render(),'Older Runs').props.disabled,true);
});

test('Mission identity changes reset history and fence overlapping old responses',async()=>{
  const pending=[];
  const h=harness((id,offset)=>new Promise((resolve,reject)=>pending.push({id,offset,resolve,reject})));
  button(h.render(),'Browse Run history').props.onClick();
  assert.equal(pending[0].id,'mission');
  h.render({missionId:'next'});
  const next=()=>h.render({missionId:'next'});
  assert.ok(button(next(),'Browse Run history'));
  button(next(),'Browse Run history').props.onClick();
  assert.equal(pending[1].id,'next');
  pending[0].reject(Error('Old Mission error'));await tick();
  assert.doesNotMatch(renderToStaticMarkup(next()),/Old Mission error/);
  assert.match(renderToStaticMarkup(next()),/Loading Run history/);
  pending[1].resolve({offset:0,limit:25,has_more:false,runs:[{job:{id:'next-run',title:'Next Mission Run',status:'pending'},evaluation:{status:'pending'}}]});await tick();
  assert.match(renderToStaticMarkup(next()),/Next Mission Run/);
  h.render({missionId:'third'});
  const third=()=>h.render({missionId:'third'});
  assert.doesNotMatch(renderToStaticMarkup(third()),/Next Mission Run/);
  button(third(),'Browse Run history').props.onClick();
  assert.deepEqual(pending.map(item=>[item.id,item.offset]),[['mission',0],['next',0],['third',0]]);
  h.dispose();
});
