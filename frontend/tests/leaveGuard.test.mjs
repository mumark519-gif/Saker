import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
const source=readFileSync(new URL('../src/lib/leaveGuard.ts',import.meta.url),'utf8');
const module={exports:{}};
new Function('module','exports',ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText)(module,module.exports);
const {checkCallbackLeaveGuard}=module.exports;
test('callback guard keeps navigation pending until explicit approval or rejection',async()=>{
  for(const allowed of [true,false]){
    let approve,cancel,settled=false;
    const promise=checkCallbackLeaveGuard((yes,no)=>{approve=yes;cancel=no;}).then(value=>{settled=true;return value;});
    await Promise.resolve();assert.equal(settled,false);
    (allowed?approve:cancel)();assert.equal(await promise,allowed);
  }
});
test('dialog failure fails closed and later callbacks cannot reverse a rejection',async()=>{
  assert.equal(await checkCallbackLeaveGuard(()=>{throw new Error('unavailable');}),false);
  assert.equal(await checkCallbackLeaveGuard((approve,cancel)=>{cancel();approve();}),false);
});
