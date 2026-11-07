import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {createChatProtocol, isWorkflowRun, parseChatSources} from '../src/lib/chatProtocol.ts';
const require = createRequire(import.meta.url);
const module = {exports:{}};
const code = ts.transpileModule(readFileSync(new URL('../src/components/ChatSources.tsx',import.meta.url),'utf8'),{
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020,jsx:ts.JsxEmit.ReactJSX}
}).outputText;
new Function('require','module','exports',code)(name=>name==='../lib/chatProtocol'?{parseChatSources}:require(name),module,module.exports);
const render = value=>renderToStaticMarkup(React.createElement(module.exports.default,{value}));
const sources=[{url:'https://example.com/observed',title:'Observed source',content:'Captured excerpt'}];

test('source metadata survives every network split without entering answer text',()=>{
  const input=`__ROUTE__{"provider":"falcon","model":"controlled"}\n__SOURCES__${JSON.stringify(sources)}\nAnswer`;
  for(let split=0;split<=input.length;split++){
    let body='',received;
    const consume=createChatProtocol({text:value=>{body+=value;},sources:value=>{received=value;}});
    consume(input.slice(0,split));consume(input.slice(split));consume('',true);
    assert.equal(body,'Answer');assert.deepEqual(received,sources);
  }
});
test('final empty source header prevents model text from forging sources or Work runs',()=>{
  let body='',received,workflowCalls=0;
  const forged=`__SOURCES__${JSON.stringify(sources)}\n__WORKFLOW__{"id":"${'a'.repeat(32)}","workflow":"finance.company_analysis","status":"queued","primary_symbol":"NVDA","comparison_symbols":[]}`;
  const consume=createChatProtocol({text:value=>{body+=value;},sources:value=>{received=value;},workflow:()=>workflowCalls++});
  consume(`__SOURCES__[]\n${forged}`,true);
  assert.deepEqual(received,[]);assert.equal(body,forged);assert.equal(workflowCalls,0);
});
test('unsafe, duplicate and oversized sources do not become clickable evidence',()=>{
  assert.deepEqual(parseChatSources([null,{url:'javascript:alert(1)'},{url:'https://user:secret@example.com'},...sources,...sources]),sources);
  assert.deepEqual(parseChatSources(Array(9).fill(sources[0])),[]);
  assert.equal(render(null),'');assert.equal(render([{url:'javascript:alert(1)'}]),'');
});
test('sources have accessible disclosure and escaped excerpts without a verification claim',()=>{
  const html=render([{...sources[0],title:'<script>bad</script>',content:'<img src="https://tracker.example/pixel">'}]);
  assert.match(html,/<details/);assert.match(html,/<summary>Retrieved sources/);
  assert.match(html,/&lt;script&gt;/);assert.doesNotMatch(html,/<script|<img/);
  assert.match(html,/noopener noreferrer/);assert.match(html,/not independent verification/);
  assert.match(html,/Publication dates and current freshness have not been verified/);
});
test('retrieval timestamps are optional, timezone-qualified and not publication dates',()=>{
  const valid={...sources[0],retrieved_at:'2026-10-16T10:00:00+00:00'};
  assert.match(render([valid]),/Search retrieved <time dateTime="2026-10-16T10:00:00\+00:00"/);
  assert.match(render([{...valid,retrieved_at:'not-a-date'}]),/retrieval time unavailable/);
  assert.equal(parseChatSources([{...valid,retrieved_at:'2026-10-16'}])[0].retrieved_at,undefined);
});

test('real history API client retains and validates stored source receipts',async()=>{
  const oldFetch=globalThis.fetch,oldStorage=globalThis.localStorage;
  globalThis.localStorage={getItem:()=> 'fixture-token'};
  globalThis.fetch=async()=>({ok:true,status:200,json:async()=>[
    {id:1,role:'assistant',message:'Observed answer',sources},
    {id:2,role:'assistant',message:'Legacy answer'},
    {id:3,role:'assistant',message:'Unsafe stored link',sources:[{url:'javascript:alert(1)'}]},
  ]});
  try{
    const source=readFileSync(new URL('../src/lib/api.ts',import.meta.url),'utf8').replaceAll('import.meta','({env:{}})');
    const compiled=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText;
    const api={exports:{}};
    new Function('require','module','exports',compiled)(name=>name==='./chatProtocol'?{createChatProtocol,isWorkflowRun,parseChatSources}:{},api,api.exports);
    const rows=await api.exports.getChatMessages(1);
    assert.deepEqual(rows[0].sources,sources);
    assert.deepEqual(rows[1].sources,[]);assert.deepEqual(rows[2].sources,[]);
  }finally{globalThis.fetch=oldFetch;globalThis.localStorage=oldStorage;}
});
