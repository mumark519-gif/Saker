import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
const source=readFileSync(new URL('../src/components/WorkView.tsx',import.meta.url),'utf8');
const file=ts.createSourceFile('WorkView.tsx',source,ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX);
let declaration;
function visit(node){if(ts.isFunctionDeclaration(node)&&node.name?.text==='rejectJobStep')declaration=node.getText(file);ts.forEachChild(node,visit);}
visit(file);assert.ok(declaration);
declaration=ts.transpileModule(declaration,{compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText;
function harness(reject=async()=>{},read=async id=>({id,status:'cancelled'})){
  const state={target:null,error:null,globalError:null,busy:false,job:{id:'original',steps:[{id:'step',title:'Send report'}]},jobs:[]};
  const pending={current:false},calls=[];
  const make=()=>new Function('selectedJob','rejectionTarget','rejectionPending','setRejectionError','setRejectionTarget','setBusy','setError','rejectWorkJobStep','getWorkJob','setSelectedJob','setJobs',`${declaration};return rejectJobStep;`)(state.job,state.target,pending,v=>state.error=v,v=>state.target=v,v=>state.busy=v,v=>state.globalError=v,async(...args)=>{calls.push(args);await reject(...args);},read,v=>state.job=v(state.job),v=>state.jobs=v(state.jobs));
  return{state,calls,invoke(...args){return make()(...args);}};
}
test('rejection captures the reviewed action without executing before confirmation',async()=>{
  const h=harness();await h.invoke('step','scope');assert.equal(h.calls.length,0);assert.equal(h.state.target.title,'Send report');
  h.state.job={id:'other'};await h.invoke('step','scope',true);assert.deepEqual(h.calls,[['original','step','scope']]);assert.equal(h.state.job.id,'other');
});
test('failed rejection keeps confirmation retryable without a false success',async()=>{
  const h=harness(async()=>{throw Error('offline');});await h.invoke('step','scope');await h.invoke('step','scope',true);
  assert.ok(h.state.target);assert.match(h.state.error,/could not confirm/);assert.equal(h.state.busy,false);
});
test('successful rejection with failed refresh does not invite repeating the action',async()=>{
  const h=harness(async()=>{},async()=>{throw Error('offline');});await h.invoke('step','scope');await h.invoke('step','scope',true);
  assert.equal(h.state.target,null);assert.match(h.state.globalError,/was rejected/);assert.equal(h.state.busy,false);
});
test('legacy run without steps can open rejection confirmation',async()=>{
  const h=harness();h.state.job={id:'legacy'};await h.invoke('step','scope');assert.equal(h.state.target.title,'Selected action');
});
