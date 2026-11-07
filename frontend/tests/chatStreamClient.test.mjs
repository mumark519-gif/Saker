import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
import {createChatProtocol} from '../src/lib/chatProtocol.ts';
const file=ts.createSourceFile('api.ts',readFileSync(new URL('../src/lib/api.ts',import.meta.url),'utf8'),ts.ScriptTarget.Latest,true,ts.ScriptKind.TS);
const declaration=file.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='streamChat');assert.ok(declaration);
const code=ts.transpileModule(declaration.getText(file).replace(/^export /,''),{compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText;
function client(body){return new Function('getToken','BASE','fetch','ApiError','createChatProtocol',`${code};return streamChat;`)(()=>null,'/api/v1',async()=>new Response(body),class extends Error{},createChatProtocol);}
test('real stream client decodes fragmented Unicode and releases its reader',async()=>{
  const bytes=new TextEncoder().encode('A thoughtful answer — with context.');
  const body=new ReadableStream({start(controller){for(const value of bytes)controller.enqueue(Uint8Array.of(value));controller.close();}});
  let observed='';const result=await client(body)(1,'question',chunk=>{observed+=chunk;});
  assert.equal(result,'A thoughtful answer — with context.');assert.equal(observed,result);assert.equal(body.locked,false);
});
test('interrupted stream preserves emitted text and releases the lock without masking failure',async()=>{
  let read=0;const body=new ReadableStream({pull(controller){if(read++===0)controller.enqueue(new TextEncoder().encode('partial'));else controller.error(Error('network interrupted'));}});
  let observed='';await assert.rejects(client(body)(1,'question',chunk=>{observed+=chunk;}),/network interrupted/);
  assert.equal(observed,'partial');assert.equal(body.locked,false);
});
test('failed consumer cancels an unfinished response and releases the reader',async()=>{
  let cancelled=false;const body=new ReadableStream({start(controller){controller.enqueue(new TextEncoder().encode('answer'));},cancel(){cancelled=true;}});
  await assert.rejects(client(body)(1,'question',()=>{throw Error('consumer failed');}),/consumer failed/);
  assert.equal(cancelled,true);assert.equal(body.locked,false);
});
