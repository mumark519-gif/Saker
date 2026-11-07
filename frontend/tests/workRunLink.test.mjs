import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
const module={exports:{}};
const code=ts.transpileModule(readFileSync(new URL('../src/lib/workRunLink.ts',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText;
new Function('module','exports',code)(module,module.exports);
const {initialWorkRunId}=module.exports;
test('an exact linked Run takes precedence over absent or unrelated recent Runs',()=>{
  const id='a'.repeat(32),url=`https://falcon.example/?work_run=${id}#/runs`;
  assert.equal(initialWorkRunId(url,[]),id);assert.equal(initialWorkRunId(url,[{id:'recent'}]),id);
  assert.equal(initialWorkRunId('https://falcon.example/#/runs',[{id:'recent'}]),'recent');
  assert.equal(initialWorkRunId('https://falcon.example/#/runs',[]),undefined);
});
test('ambiguous and malformed handoffs never select unrelated work or expose the URL',()=>{
  for(const url of ['invalid-secret-url','https://falcon.example/?work_run=','https://falcon.example/?work_run=bad',`https://falcon.example/?work_run=${'b'.repeat(32)}&work_run=${'c'.repeat(32)}`]){
    assert.throws(()=>initialWorkRunId(url,[{id:'recent'}]),error=>/link is invalid/.test(error.message)&&!error.message.includes(url));
  }
});
