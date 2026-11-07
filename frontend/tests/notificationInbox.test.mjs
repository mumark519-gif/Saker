import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require=createRequire(import.meta.url);
const code=ts.transpileModule(readFileSync(new URL('../src/components/NotificationInbox.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const tick=()=>new Promise(done=>setImmediate(done));
const notice={id:'notice',kind:'mission_deadline',mission_id:'mission',title:'Mission deadline reached',message:'No completion is claimed.',created_at:'2026-10-04T00:00:00Z',read_at:null};
const page={notifications:[notice],offset:0,limit:25,has_more:false,unread_count:1,work_enabled:true};
function harness(api,onReviewRun){
  const state=[],effects=[];let cursor=0,disposed=false,writesAfterDispose=0,reviews=0;
  const hooks={useState(initial){const i=cursor++;if(!(i in state))state[i]=initial;return[state[i],value=>{if(disposed)writesAfterDispose++;state[i]=typeof value==='function'?value(state[i]):value;}];},useRef(initial){const i=cursor++;if(!(i in state))state[i]={current:initial};return state[i];},useEffect(callback,deps){const i=cursor++;if(!effects[i])effects[i]={cleanup:callback(),deps};}};
  const module={exports:{}};
  new Function('require','module','exports',code)(name=>name==='react'?hooks:name==='../lib/api'?api:require(name),module,module.exports);
  return{render(){cursor=0;return module.exports.default({onReviewMissions:()=>reviews++,onReviewRun});},dispose(){disposed=true;effects.forEach(effect=>effect?.cleanup?.());},get writesAfterDispose(){return writesAfterDispose;},get reviews(){return reviews;}};
}
function find(tree,predicate){if(!React.isValidElement(tree))return;if(predicate(tree))return tree;for(const child of React.Children.toArray(tree.props.children)){const found=find(child,predicate);if(found)return found;}}
const button=(tree,label)=>find(tree,node=>node.type==='button'&&node.props.children===label);
const preference=tree=>find(tree,node=>node.type==='input');

test('Decision request notice opens its exact Run without claiming current approval validity',async()=>{
  const reviewed=[];
  const h=harness({listNotifications:async()=>({...page,notifications:[{...notice,kind:'decision_requested',mission_id:null,work_job_id:'exact-run',title:'Work Decision requested'}]})},id=>reviewed.push(id));
  h.render();await tick();
  assert.match(renderToStaticMarkup(h.render()),/Older Decision notices do not establish that an approval is still pending or valid/);
  button(h.render(),'Review Run').props.onClick();assert.deepEqual(reviewed,['exact-run']);
});

test('failed older page retries its exact offset and duplicate clicks issue one request',async()=>{
  const calls=[];let rejectOlder;let fail=true;
  const h=harness({listNotifications:async(offset,limit)=>{
    calls.push([offset,limit]);
    if(offset===25&&fail)return new Promise((resolve,reject)=>{rejectOlder=reject;});
    return {...page,offset,has_more:offset===0};
  }});
  h.render();await tick();
  const older=button(h.render(),'Older notifications').props.onClick;
  older();older();assert.deepEqual(calls,[[0,25],[25,25]]);
  rejectOlder(Error('secret'));await tick();
  assert.match(renderToStaticMarkup(h.render()),/could not be loaded/);
  fail=false;button(h.render(),'Refresh notifications').props.onClick();await tick();
  assert.deepEqual(calls,[[0,25],[25,25],[25,25]]);
  assert.equal(button(h.render(),'Previous notifications').props.disabled,false);
});
test('persisted inbox loads, escapes content, pages and offers Mission navigation',async()=>{
  const calls=[];const h=harness({listNotifications:async(offset,limit)=>{calls.push([offset,limit]);return {...page,offset,has_more:offset===0,notifications:[{...notice,title:'<script>unsafe</script>'}]};}});
  assert.match(renderToStaticMarkup(h.render()),/Loading persisted notifications/);await tick();
  const html=renderToStaticMarkup(h.render());assert.match(html,/&lt;script&gt;unsafe/);assert.match(html,/1 unread notices/);assert.match(html,/Email and push delivery are not connected/);
  button(h.render(),'Older notifications').props.onClick();await tick();assert.deepEqual(calls,[[0,25],[25,25]]);
  button(h.render(),'Previous notifications').props.onClick();await tick();assert.deepEqual(calls[2],[0,25]);
  button(h.render(),'Review Missions').props.onClick();assert.equal(h.reviews,1);
});
test('preference changes are single-flight and only authoritative refresh changes the checkbox',async()=>{
  let resolve;let enabled=true;const calls=[];
  const h=harness({listNotifications:async()=>({...page,work_enabled:enabled}),setWorkNotifications:value=>{calls.push(value);return new Promise(done=>{resolve=()=>{enabled=value;done();};});}});
  h.render();await tick();const handler=preference(h.render()).props.onChange;
  handler({target:{checked:false}});handler({target:{checked:false}});
  assert.deepEqual(calls,[false]);assert.equal(preference(h.render()).props.checked,true);assert.equal(preference(h.render()).props.disabled,true);
  resolve();await tick();assert.equal(preference(h.render()).props.checked,false);assert.equal(preference(h.render()).props.disabled,false);
});
test('failed read retains unread state, disables mutations and recovers through refresh',async()=>{
  let reads=0;const h=harness({listNotifications:async()=>page,markNotificationRead:async id=>{assert.equal(id,'notice');reads++;throw Error('private provider details');}});
  h.render();await tick();button(h.render(),'Mark read').props.onClick();await tick();
  const tree=h.render(),html=renderToStaticMarkup(tree);assert.match(html,/change was not confirmed/);assert.doesNotMatch(html,/private provider details/);assert.equal(button(tree,'Mark read').props.disabled,true);
  button(tree,'Mark read').props.onClick();assert.equal(reads,1);
  button(tree,'Refresh notifications').props.onClick();await tick();assert.equal(button(h.render(),'Mark read').props.disabled,false);
});
test('failed initial load is retryable, empty state is honest and unmounted responses do not write state',async()=>{
  let fail=true;const h=harness({listNotifications:async()=>{if(fail)throw Error('secret');return {...page,notifications:[],unread_count:0};}});
  h.render();await tick();assert.match(renderToStaticMarkup(h.render()),/could not be loaded/);
  fail=false;button(h.render(),'Refresh notifications').props.onClick();await tick();assert.match(renderToStaticMarkup(h.render()),/No notifications in this page/);
  let resolve;const late=harness({listNotifications:()=>new Promise(done=>{resolve=done;})});late.render();late.dispose();resolve(page);await tick();assert.equal(late.writesAfterDispose,0);
});
