import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
const file=ts.createSourceFile('ChatView.tsx',readFileSync(new URL('../src/components/ChatView.tsx',import.meta.url),'utf8'),ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX);
let declaration;
function visit(n){if(ts.isFunctionDeclaration(n)&&n.name?.text==='copyResponse')declaration=n.getText(file);ts.forEachChild(n,visit);}visit(file);assert.ok(declaration);
const code=ts.transpileModule(declaration,{compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText;
function harness(clipboard){const state={copied:4,error:null},generation={current:0};return {state,generation,copy:new Function('navigator','setCopied','setError','workSubmissionGeneration',`${code};return copyResponse;`)({clipboard},v=>state.copied=v,v=>state.error=v,generation)};}
test('missing clipboard cannot claim successful copy',async()=>{
  const h=harness(undefined);await h.copy('answer',2);assert.equal(h.state.copied,null);assert.match(h.state.error,/manually/);
});
test('denied clipboard write is recoverable and cannot claim success',async()=>{
  const h=harness({writeText:async()=>{throw Error('denied');}});await h.copy('answer',2);assert.equal(h.state.copied,null);assert.match(h.state.error,/try again/);
});
test('copy status changes only after the exact response was written',async()=>{
  let finish;const writes=[];const h=harness({writeText:text=>{writes.push(text);return new Promise(resolve=>{finish=resolve;});}});
  const pending=h.copy('exact answer',2);assert.equal(h.state.copied,null);assert.deepEqual(writes,['exact answer']);finish();await pending;assert.equal(h.state.copied,2);assert.equal(h.state.error,null);
});
test('late clipboard completion or failure cannot affect another conversation',async()=>{
  for(const denied of [false,true]){
    let finish;const h=harness({writeText:()=>new Promise((resolve,reject)=>{finish=()=>denied?reject(Error('denied')):resolve();})});
    const pending=h.copy('old response',2);h.generation.current++;h.state.copied=9;finish();await pending;
    assert.equal(h.state.copied,9);assert.equal(h.state.error,null);
  }
});
