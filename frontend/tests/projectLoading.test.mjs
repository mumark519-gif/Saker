import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
const source=readFileSync(new URL('../src/components/ProductView.tsx',import.meta.url),'utf8');
const file=ts.createSourceFile('ProductView.tsx',source,ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX);
let callback;
function visit(node){
  if(ts.isCallExpression(node)&&node.expression.getText(file)==='useEffect'&&node.arguments[0]?.getText(file).includes('setProjectsLoadError'))callback=node.arguments[0].getText(file);
  ts.forEachChild(node,visit);
}
visit(file);
assert.ok(callback,'Projects load effect must exist');
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function load(listProjects,surface='projects'){
  const state={projects:[{id:'old'}],loading:false,error:null};
  const cleanup=new Function('surface','listProjects','setProjectsLoading','setProjectsLoadError','setProjects',`return (${callback})();`)(surface,listProjects,value=>state.loading=value,value=>state.error=value,value=>state.projects=value);
  return {state,cleanup};
}
test('failed project loads preserve prior data and end loading with an error',async()=>{
  const h=load(async()=>{throw Error('offline');});assert.equal(h.state.loading,true);await tick();
  assert.deepEqual(h.state.projects,[{id:'old'}]);assert.equal(h.state.loading,false);assert.match(h.state.error,/could not be loaded/);
});
test('successful empty project response is distinct from a loading failure',async()=>{
  const h=load(async()=>[]);await tick();assert.deepEqual(h.state,{projects:[],loading:false,error:null});
});
test('project load ignores responses after the screen effect is cleaned up',async()=>{
  let resolve;const h=load(()=>new Promise(done=>{resolve=done;}));h.cleanup();resolve([{id:'late'}]);await tick();
  assert.deepEqual(h.state.projects,[{id:'old'}]);
});
test('project loading does not request data for unrelated screens',()=>{
  let calls=0;load(async()=>{calls++;return [];},'settings');assert.equal(calls,0);
});
