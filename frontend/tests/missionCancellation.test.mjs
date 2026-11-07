import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
const file=ts.createSourceFile('WorkView.tsx',readFileSync(new URL('../src/components/WorkView.tsx',import.meta.url),'utf8'),ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX);
let declaration;
function visit(n){if(ts.isFunctionDeclaration(n)&&n.name?.text==='changeMission')declaration=n.getText(file);ts.forEachChild(n,visit);}visit(file);
assert.ok(declaration);
const code=ts.transpileModule(declaration,{compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText;
function harness(api=async id=>({id,status:'cancelled'})){
  const state={target:null,error:null,busy:false,missions:[{id:'a',status:'active'}]},pending={current:false},calls=[];
  return {state,calls,invoke(...args){return new Function('missionCancelTarget','missionCancellationPending','setMissionCancelTarget','setMissionCancelError','setBusy','setError','changeWorkMissionState','setMissions','message',`${code};return changeMission;`)(state.target,pending,v=>state.target=v,v=>state.error=v,v=>state.busy=v,()=>{},async(...a)=>{calls.push(a);return api(...a);},v=>state.missions=v(state.missions),e=>e.message)(...args);}};
}
test('Mission cancellation confirms the captured target before calling API',async()=>{
  const h=harness();await h.invoke({id:'a',title:'Reviewed'},'cancelled');assert.equal(h.calls.length,0);
  await h.invoke({id:'b'},'cancelled',true);assert.deepEqual(h.calls,[['a','cancelled']]);assert.equal(h.state.target,null);assert.equal(h.state.missions[0].status,'cancelled');
});
test('failed Mission cancellation preserves target and saved state for retry',async()=>{
  const h=harness(async()=>{throw Error('offline');});await h.invoke({id:'a'},'cancelled');await h.invoke({id:'a'},'cancelled',true);
  assert.equal(h.state.target.id,'a');assert.equal(h.state.error,'offline');assert.equal(h.state.missions[0].status,'active');assert.equal(h.state.busy,false);
});
test('pending Mission cancellation cannot be submitted twice',async()=>{
  let finish;const h=harness(()=>new Promise(resolve=>{finish=resolve;}));await h.invoke({id:'a'},'cancelled');const running=h.invoke({id:'a'},'cancelled',true);await h.invoke({id:'a'},'cancelled',true);assert.equal(h.calls.length,1);finish({id:'a',status:'cancelled'});await running;
});
