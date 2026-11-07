import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
const require=createRequire(import.meta.url);
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function find(tree,predicate){if(!React.isValidElement(tree))return;if(predicate(tree))return tree;for(const child of React.Children.toArray(tree.props.children)){const match=find(child,predicate);if(match)return match;}}
function harness(updateProject,autoOpen=true){
  const state=[],saved=[],effects=[];let cursor=0,focusCount=0;
  const hooks={useEffect(callback,deps){const i=cursor++;const old=effects[i];if(!old||deps.some((value,index)=>value!==old.deps[index]))effects[i]={callback,deps,pending:true};},useState(initial){const i=cursor++;if(!(i in state))state[i]=initial;return[state[i],v=>{state[i]=v;}];},useRef(initial){const i=cursor++;if(!(i in state))state[i]={current:initial};return state[i];},useId(){return 'project-editor';}};
  const code=ts.transpileModule(readFileSync(new URL('../src/components/ProjectEditor.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
  const module={exports:{}};
  new Function('require','module','exports',code)(name=>name==='react'?hooks:name==='../lib/api'?{updateProject}:require(name),module,module.exports);
  const h={saved,get focusCount(){return focusCount;},render(){cursor=0;const tree=module.exports.default({project:{id:'p',name:'Original',description:'Context',instructions:'Prior instructions'},onSaved:p=>saved.push(p)});find(tree,n=>n.type==='button').ref.current={focus(){focusCount++;}};effects.forEach(effect=>{if(effect?.pending){effect.pending=false;effect.callback();}});return tree;}};
  if(autoOpen)find(h.render(),n=>n.type==='button').props.onClick();return h;
}
test('project editor does not steal initial focus and restores focus after closing',()=>{
  const h=harness(async()=>({}),false);const initial=h.render();assert.equal(h.focusCount,0);
  find(initial,n=>n.type==='button').props.onClick();h.render();assert.equal(h.focusCount,0);
  find(h.render(),n=>n.type==='button'&&n.props.children==='Cancel').props.onClick();h.render();assert.equal(h.focusCount,1);
});
test('project editor preserves failed edits and updates only after successful retry',async()=>{
  let fail=true;const calls=[];
  const h=harness(async(id,body)=>{calls.push({id,body});if(fail)throw Error('offline');return{id,...body};});
  find(h.render(),n=>n.type==='input').props.onChange({target:{value:' Updated '}});
  const submit=()=>find(h.render(),n=>n.type==='form').props.onSubmit({preventDefault(){}});
  await submit();assert.deepEqual(h.saved,[]);assert.ok(find(h.render(),n=>n.props.role==='alert'));assert.equal(find(h.render(),n=>n.type==='input').props.value,' Updated ');
  fail=false;await submit();assert.equal(h.saved[0].name,'Updated');assert.equal(find(h.render(),n=>n.type==='form'),undefined);
  assert.deepEqual(calls[0],{id:'p',body:{name:'Updated',description:'Context',instructions:'Prior instructions'}});
});
test('project editor cancellation does not persist draft',()=>{
  let calls=0;const h=harness(async()=>{calls++;});find(h.render(),n=>n.type==='input').props.onChange({target:{value:'Draft'}});
  find(h.render(),n=>n.type==='button'&&n.props.children==='Cancel').props.onClick();assert.equal(calls,0);
  find(h.render(),n=>n.type==='button').props.onClick();assert.equal(find(h.render(),n=>n.type==='input').props.value,'Original');
});
test('project editor disclosure closes and Escape does not propagate to navigation',()=>{
  const h=harness(async()=>{throw Error('unexpected save');});
  assert.equal(find(h.render(),n=>n.type==='button').props['aria-expanded'],true);
  find(h.render(),n=>n.type==='button').props.onClick();assert.equal(find(h.render(),n=>n.type==='form'),undefined);
  find(h.render(),n=>n.type==='button').props.onClick();let stopped=false;
  find(h.render(),n=>n.type==='form').props.onKeyDown({key:'Escape',stopPropagation(){stopped=true;}});
  assert.equal(stopped,true);assert.equal(find(h.render(),n=>n.type==='form'),undefined);
});
test('project editor prevents duplicate saves and rejects blank names',async()=>{
  let calls=0,resolve;const h=harness(()=>{calls++;return new Promise(done=>{resolve=done;});});
  find(h.render(),n=>n.type==='input').props.onChange({target:{value:'   '}});await find(h.render(),n=>n.type==='form').props.onSubmit({preventDefault(){}});assert.equal(calls,0);
  find(h.render(),n=>n.type==='input').props.onChange({target:{value:'Valid'}});
  const submit=find(h.render(),n=>n.type==='form').props.onSubmit;const first=submit({preventDefault(){}});await submit({preventDefault(){}});assert.equal(calls,1);
  resolve({id:'p',name:'Valid'});await first;await tick();assert.equal(h.saved.length,1);
});
