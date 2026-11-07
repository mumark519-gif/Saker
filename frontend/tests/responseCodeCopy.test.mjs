import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import React from 'react';
import ts from 'typescript';
const require=createRequire(import.meta.url);
const file=ts.createSourceFile('ResponseContent.tsx',readFileSync(new URL('../src/components/ResponseContent.tsx',import.meta.url),'utf8'),ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX);
const functions=file.statements.filter(n=>ts.isFunctionDeclaration(n)&&['plainText','CodeBlock'].includes(n.name?.text)).map(n=>n.getText(file)).join('\n');
const code=ts.transpileModule(functions,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020,jsx:ts.JsxEmit.ReactJSX}}).outputText;
function harness(writeText){
  const state=[],refs=[],cleanups=[];let cursor=0,refCursor=0;
  const useState=initial=>{const i=cursor++;if(!(i in state))state[i]=initial;return[state[i],v=>state[i]=v];};
  const useRef=initial=>{const i=refCursor++;return refs[i]??(refs[i]={current:initial});};
  const useEffect=effect=>{const cleanup=effect();if(cleanup)cleanups.push(cleanup);};
  const component=new Function('require','exports','Children','isValidElement','useState','useRef','useEffect','navigator',`${code};return CodeBlock;`)(require,{},React.Children,React.isValidElement,useState,useRef,useEffect,{clipboard:{writeText}});
  return {state,unmount(){cleanups.forEach(fn=>fn());},render(text){cursor=0;refCursor=0;return component({children:React.createElement('code',null,text)});}};
}
const button=tree=>tree.props.children[0].props.children[1];
const tick=()=>new Promise(resolve=>setImmediate(resolve));
test('code copy is single-flight and only confirms the snapshot actually copied',async()=>{
  let finish;const writes=[];const h=harness(text=>{writes.push(text);return new Promise(resolve=>{finish=resolve;});});
  const copy=button(h.render('partial')).props.onClick;copy();copy();assert.deepEqual(writes,['partial']);
  h.render('complete');finish();await tick();assert.equal(h.state[0],'idle');
});
test('code copy confirms success, reports denial, and ignores unmounted completion',async()=>{
  const success=harness(async()=>{});button(success.render('code')).props.onClick();await tick();assert.equal(success.state[0],'copied');
  const denied=harness(async()=>{throw Error('denied');});button(denied.render('code')).props.onClick();await tick();assert.equal(denied.state[0],'error');
  let finish;const closed=harness(()=>new Promise(resolve=>{finish=resolve;}));button(closed.render('code')).props.onClick();closed.unmount();finish();await tick();assert.equal(closed.state[0],'copying');
});
