import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
const source=readFileSync(new URL('../src/lib/locationDecision.ts',import.meta.url),'utf8');
const module={exports:{}};
new Function('module','exports',ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText)(module,module.exports);

function fixture() {
  let location={url:'/artifacts',index:2}, decide;
  const calls=[];
  const guard=module.exports.createLocationDecision({
    read:()=>location,
    restore:(previous,target)=>calls.push(['restore',previous,target]),
    accept:target=>calls.push(['accept',target]),
    check:()=>new Promise(resolve=>{decide=resolve;})
  },location);
  return {guard,calls,set:next=>{location=next;},decide:value=>decide(value)};
}
test('Back keeps rendered editor until decision and denial never accepts target',async()=>{
  const f=fixture();f.set({url:'/runs',index:1});const pending=f.guard.changed();
  assert.equal(f.calls[0][0],'restore');assert.equal(f.calls.length,1);
  f.decide(false);await pending;assert.equal(f.calls.length,1);
});
test('approval accepts exact requested URL, including context query',async()=>{
  const f=fixture();const target={url:'/finance?finance_run=abc',index:3};f.set(target);
  const pending=f.guard.changed();f.decide(true);await pending;
  assert.deepEqual(f.calls.at(-1),['accept',target]);
});
test('restoration event cannot create a duplicate decision',async()=>{
  const f=fixture();f.set({url:'/runs',index:1});const pending=f.guard.changed();
  f.set({url:'/artifacts',index:2});await f.guard.changed();
  f.decide(true);await pending;assert.equal(f.calls.filter(x=>x[0]==='accept').length,1);
});
test('new shell navigation or disposal invalidates an outstanding approval',async()=>{
  for(const operation of ['remember','dispose']){
    const f=fixture();f.set({url:'/runs',index:1});const pending=f.guard.changed();
    if(operation==='remember')f.guard.remember({url:'/chat',index:4});else f.guard.dispose();
    f.decide(true);await pending;assert.equal(f.calls.filter(x=>x[0]==='accept').length,0);
  }
});

test('decision rejection is visible, fails closed and allows a fresh retry',async()=>{
  let checks=0,errors=0,accepts=0;
  const guard=module.exports.createLocationDecision({
    read:()=>({url:'/runs',index:1}),restore(){},accept(){accepts++;},onError(){errors++;},
    async check(){if(++checks===1)throw new Error('dialog failed');return true;}
  },{url:'/code',index:2});
  await guard.changed();assert.equal(errors,1);assert.equal(accepts,0);
  await guard.changed();assert.equal(accepts,1);
});
test('failed restore never asks for discard and failed accept does not remember target',async()=>{
  let errors=0,checks=0,failRestore=true,failAccept=true;
  const guard=module.exports.createLocationDecision({
    read:()=>({url:'/runs',index:1}),
    restore(){if(failRestore)throw new Error('history unavailable');},
    accept(){if(failAccept)throw new Error('commit unavailable');},
    async check(){checks++;return true;},onError(){errors++;}
  },{url:'/code',index:2});
  await guard.changed();assert.equal(checks,0);
  failRestore=false;await guard.changed();assert.equal(checks,1);
  failAccept=false;await guard.changed();assert.equal(checks,2);assert.equal(errors,2);
});
test('disposed controller cannot request another decision or accept a location',async()=>{
  let calls=0;
  const guard=module.exports.createLocationDecision({read:()=>({url:'/runs',index:1}),restore(){calls++;},accept(){calls++;},async check(){calls++;return true;}},{url:'/code',index:2});
  guard.dispose();guard.remember({url:'/chat',index:3});await guard.changed();assert.equal(calls,0);
});
