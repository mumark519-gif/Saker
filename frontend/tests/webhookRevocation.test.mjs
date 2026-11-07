import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
const file=ts.createSourceFile('WorkView.tsx',readFileSync(new URL('../src/components/WorkView.tsx',import.meta.url),'utf8'),ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX);
let declaration;
function visit(n){if(ts.isFunctionDeclaration(n)&&n.name?.text==='revokeMissionWebhook')declaration=n.getText(file);ts.forEachChild(n,visit);}visit(file);assert.ok(declaration);
const code=ts.transpileModule(declaration,{compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText;
function harness(api=async()=>{},refresh=async()=>{}){
  const state={target:null,error:null,globalError:null,busy:false,credential:{missionId:'a'}},pending={current:false},calls=[];
  return {state,calls,invoke(...args){return new Function('webhookRevokeTarget','webhookRevocationPending','setWebhookRevokeTarget','setWebhookRevokeError','setBusy','setError','revokeWorkMissionWebhook','setWebhookCredential','refreshMissionList','message',`${code};return revokeMissionWebhook;`)(state.target,pending,v=>state.target=v,v=>state.error=v,v=>state.busy=v,v=>state.globalError=v,async id=>{calls.push(id);await api(id);},v=>state.credential=v(state.credential),refresh,e=>e.message)(...args);}};
}
test('webhook revocation waits for confirmation and targets reviewed Mission',async()=>{
  const h=harness();await h.invoke({id:'a'});assert.equal(h.calls.length,0);await h.invoke({id:'b'},true);assert.deepEqual(h.calls,['a']);assert.equal(h.state.target,null);assert.equal(h.state.credential,null);
});
test('failed revocation retains dialog and credential for retry',async()=>{
  const h=harness(async()=>{throw Error('offline');});await h.invoke({id:'a'});await h.invoke({id:'a'},true);assert.equal(h.state.target.id,'a');assert.equal(h.state.credential.missionId,'a');assert.equal(h.state.error,'offline');assert.equal(h.state.busy,false);
});
test('successful revocation with failed refresh does not offer revocation retry',async()=>{
  const h=harness(async()=>{},async()=>{throw Error('offline');});await h.invoke({id:'a'});await h.invoke({id:'a'},true);assert.equal(h.state.target,null);assert.match(h.state.globalError,/was revoked/);assert.equal(h.state.busy,false);
});
test('pending revocation prevents duplicate API requests',async()=>{
  let finish;const h=harness(()=>new Promise(resolve=>{finish=resolve;}));await h.invoke({id:'a'});const running=h.invoke({id:'a'},true);await h.invoke({id:'a'},true);assert.equal(h.calls.length,1);finish();await running;
});
