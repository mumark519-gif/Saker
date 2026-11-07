import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
const require=createRequire(import.meta.url);
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function harness(deleteProject) {
  const state=[];let cursor=0;const deleted=[];
  const hooks={useState(initial){const i=cursor++;if(!(i in state))state[i]=initial;return[state[i],v=>{state[i]=v;}];},useRef(initial){const i=cursor++;if(!(i in state))state[i]={current:initial};return state[i];}};
  const code=ts.transpileModule(readFileSync(new URL('../src/components/ProjectDeleteButton.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
  const module={exports:{}};
  new Function('require','module','exports',code)(name=>name==='react'?hooks:name==='../lib/api'?{deleteProject}:name==='./ConfirmDialog'?{default:'dialog'}:require(name),module,module.exports);
  return {deleted,render(){cursor=0;return React.Children.toArray(module.exports.default({project:{id:'p',name:'Research'},onDeleted:id=>deleted.push(id)}).props.children);}};
}
test('project delete cancellation does not call API',()=>{
  let calls=0;const h=harness(async()=>{calls++;});
  h.render()[0].props.onClick();
  const dialog=h.render()[1];assert.match(dialog.props.description,/Code files/);assert.match(dialog.props.description,/kept outside/);
  dialog.props.onCancel();assert.equal(h.render().length,1);assert.equal(calls,0);
});
test('project delete failure preserves entry and supports retry',async()=>{
  let fail=true;const h=harness(async()=>{if(fail)throw Error('offline');});
  h.render()[0].props.onClick();h.render()[1].props.onConfirm();await tick();
  assert.equal(h.deleted.length,0);assert.ok(h.render()[1].props.error);assert.equal(h.render()[1].props.busy,false);
  fail=false;h.render()[1].props.onConfirm();await tick();assert.deepEqual(h.deleted,['p']);assert.equal(h.render().length,1);
});
test('project delete guards duplicate submits and cancellation while pending',async()=>{
  let finish,calls=0;const h=harness(()=>{calls++;return new Promise(resolve=>{finish=resolve;});});
  h.render()[0].props.onClick();const dialog=h.render()[1];dialog.props.onConfirm();dialog.props.onConfirm();dialog.props.onCancel();
  assert.equal(calls,1);assert.equal(h.render()[1].props.busy,true);assert.deepEqual(h.deleted,[]);
  finish();await tick();assert.deepEqual(h.deleted,['p']);
});
