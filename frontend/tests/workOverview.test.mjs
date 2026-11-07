import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require=createRequire(import.meta.url);
function compile(path){return ts.transpileModule(readFileSync(new URL(path,import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;}
const code=compile('../src/components/WorkOverview.tsx');
const polling={exports:{}};
new Function('module','exports',compile('../src/lib/workPolling.ts'))(polling,polling.exports);
class ApiError extends Error {constructor(status){super('private provider secret');this.status=status;}}
const tick=()=>new Promise(done=>setImmediate(done));
const preview={items:[],total:0,has_more:false,offset:0,limit:5};
const value={as_of:'2026-10-05T00:00:00Z',project_id:null,run_status_counts:{completed:105,waiting_approval:1},mission_status_counts:{active:1},
  attention_runs:{items:[{id:'old-run',title:'<Old review>',status:'waiting_approval'}],total:1,has_more:false,offset:0,limit:5},
  active_missions:preview,upcoming_missions:preview,recent_proof:{items:[],inspected:10,withheld:10,has_more:true},
  recent_deliverables:preview,connections:preview};
function harness(load){
  const state=[],effects=[],timers=new Map(),opened=[],routes=[];let cursor=0,disposed=false,writes=0,nextTimer=0;
  const hooks={useState(initial){const i=cursor++;if(!(i in state))state[i]=initial;return[state[i],next=>{if(disposed)writes++;state[i]=typeof next==='function'?next(state[i]):next;}];},
    useRef(initial){const i=cursor++;if(!(i in state))state[i]={current:initial};return state[i];},
    useCallback(callback){const i=cursor++;if(!(i in state))state[i]=callback;return state[i];},
    useEffect(callback){const i=cursor++;if(!effects[i])effects[i]={cleanup:callback()};}};
  const module={exports:{}};
  new Function('require','module','exports','window',code)(name=>name==='react'?hooks:name==='../lib/api'?{getWorkOverview:load,ApiError}:name==='../lib/workPolling'?polling.exports:require(name),module,module.exports,
    {setTimeout(callback){timers.set(++nextTimer,callback);return nextTimer;},clearTimeout(id){timers.delete(id);}});
  return{render(busy=false){cursor=0;return module.exports.default({busy,onOpenRun:id=>opened.push(id),onNavigate:route=>routes.push(route)});},
    poll(){const [id,callback]=timers.entries().next().value;timers.delete(id);callback();},
    dispose(){disposed=true;effects.forEach(effect=>effect?.cleanup?.());},get writes(){return writes;},timers,opened,routes};
}
function find(tree,predicate){if(!React.isValidElement(tree))return;if(predicate(tree))return tree;for(const child of React.Children.toArray(tree.props.children)){const found=find(child,predicate);if(found)return found;}}
const button=(tree,label)=>find(tree,node=>node.type==='button'&&node.props.children===label);

test('account overview uses server totals and exact Run identity without inventing Proof',async()=>{
  const h=harness(async()=>value);
  assert.match(renderToStaticMarkup(h.render()),/Refreshing persisted account activity/);await tick();
  const tree=h.render(),html=renderToStaticMarkup(tree);
  assert.match(html,/105|Attention-needed Runs · 1/);assert.match(html,/&lt;Old review&gt;/);
  assert.match(html,/10 withheld for missing or invalid completion evidence/);
  assert.match(html,/not an account-wide verified total|not a live provider health check/);
  assert.doesNotMatch(html,/Completion Proof passed/);
  find(tree,node=>node.type==='button'&&node.props.children?.[0]?.props?.children==='<Old review>').props.onClick();
  assert.deepEqual(h.opened,['old-run']);
  button(tree,'Open Proof library').props.onClick();assert.deepEqual(h.routes,['proof']);
});

test('refresh is single-flight and unmounted completion cannot update state',async()=>{
  let resolve,calls=0;const h=harness(()=>{calls++;return new Promise(done=>{resolve=done;});});
  const tree=h.render();button(tree,'Refresh account overview').props.onClick();h.poll();
  assert.equal(calls,1);h.dispose();resolve(value);await tick();assert.equal(h.writes,0);assert.equal(h.timers.size,0);
});

test('failed polling preserves dated snapshot but disables stale review actions and can recover',async()=>{
  let fail=false;const h=harness(async()=>{if(fail)throw Error('private provider secret');return value;});
  h.render();await tick();fail=true;h.poll();await tick();
  const tree=h.render(),html=renderToStaticMarkup(tree);
  assert.match(html,/Previous records may be stale/);assert.doesNotMatch(html,/private provider secret/);
  assert.equal(button(tree,'Open Decision inbox').props.disabled,true);
  fail=false;button(tree,'Refresh account overview').props.onClick();await tick();
  assert.equal(button(h.render(),'Open Decision inbox').props.disabled,false);
});

test('access failure is explicit and zero records are not fake progress',async()=>{
  const denied=harness(async()=>{throw new ApiError(403);});denied.render();await tick();
  assert.match(renderToStaticMarkup(denied.render()),/Check your session and permissions/);
  assert.doesNotMatch(renderToStaticMarkup(denied.render()),/private provider secret|No owned Runs/);
  const empty=harness(async()=>({...value,run_status_counts:{},attention_runs:preview,recent_proof:{items:[],inspected:0,withheld:0,has_more:false}}));
  empty.render();await tick();const html=renderToStaticMarkup(empty.render(true));assert.match(html,/No owned Runs recorded/);assert.doesNotMatch(html,/100%/);
  assert.equal(button(empty.render(true),'Open Connections').props.disabled,true);
});

test('attention paging is bounded, single-flight and retries the exact failed page',async()=>{
  let rejectPage,fail=true;const calls=[];
  const h=harness((projectId,offset)=>{
    assert.equal(projectId,undefined);calls.push(offset);
    if(offset===5&&fail)return new Promise((_,reject)=>{rejectPage=reject;});
    return Promise.resolve({...value,attention_runs:{...value.attention_runs,total:7,offset,has_more:offset===0}});
  });
  h.render();await tick();const next=button(h.render(),'Next attention Runs').props.onClick;next();next();
  assert.deepEqual(calls,[0,5]);rejectPage(Error('secret'));await tick();
  assert.equal(button(h.render(),'Next attention Runs').props.disabled,true);
  fail=false;button(h.render(),'Refresh account overview').props.onClick();await tick();
  assert.deepEqual(calls,[0,5,5]);assert.equal(button(h.render(),'Previous attention Runs').props.disabled,false);
  button(h.render(),'Previous attention Runs').props.onClick();await tick();assert.deepEqual(calls,[0,5,5,0]);
});
