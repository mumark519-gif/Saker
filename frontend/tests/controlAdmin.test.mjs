import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require=createRequire(import.meta.url);
const code=ts.transpileModule(readFileSync(new URL('../src/components/ControlCenter.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function harness(getAdminOverview){
  const state=[];let cursor=0,loaded=false;
  const hooks={useState(initial){const i=cursor++;if(!(i in state))state[i]=initial;return[state[i],value=>{state[i]=typeof value==='function'?value(state[i]):value;}];},useEffect(callback){if(!loaded){loaded=true;callback();}}};
  const module={exports:{}};
  new Function('require','module','exports',code)(name=>name==='react'?hooks:name==='../lib/api'?{getAdminOverview}:require(name),module,module.exports);
  return()=>{cursor=0;return module.exports.default({section:'admin',onMenuClick(){}});};
}
function find(tree,predicate){if(!React.isValidElement(tree))return;if(predicate(tree))return tree;for(const child of React.Children.toArray(tree.props.children)){const found=find(child,predicate);if(found)return found;}}
test('admin refresh invokes the shared client once and authorizes only after a response',async()=>{
  let calls=0,resolve;
  const render=harness(()=>{calls++;return new Promise(done=>{resolve=done;});});
  assert.match(renderToStaticMarkup(render()),/Not verified/);
  assert.equal(calls,1);resolve({users:7});await tick();
  assert.match(renderToStaticMarkup(render()),/Authorized/);
  find(render(),node=>node.type==='button'&&node.props.children==='Refresh').props.onClick();
  assert.equal(calls,2);resolve({users:8});await tick();
});
test('admin permission failure remains visible and never advertises authorization',async()=>{
  const render=harness(async()=>{throw Error('Platform administrator permission required');});
  render();await tick();const html=renderToStaticMarkup(render());
  assert.match(html,/Platform administrator permission required/);
  assert.match(html,/Not verified/);assert.doesNotMatch(html,/>Authorized</);
});
