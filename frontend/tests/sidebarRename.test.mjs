import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
const require=createRequire(import.meta.url);
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function find(tree,predicate) {
  if(!React.isValidElement(tree))return;
  if(predicate(tree))return tree;
  for(const child of React.Children.toArray(tree.props.children)){const match=find(child,predicate);if(match)return match;}
}
function harness(renameChat, getSubscription=async()=>({plan:'pro'}), projectChat=false) {
  const state=[],effects=[];let cursor=0;
  const hooks={
    useState(initial){const i=cursor++;if(!(i in state))state[i]=initial;return[state[i],value=>{state[i]=typeof value==='function'?value(state[i]):value;}];},
    useRef(initial){const i=cursor++;if(!(i in state))state[i]={current:initial};return state[i];},
    useId(){return 'sidebar-help-title';},
    useMemo(callback){return callback();},
    useEffect(callback){const i=cursor++;if(!effects[i])effects[i]=callback;},
  };
  const code=ts.transpileModule(readFileSync(new URL('../src/components/Sidebar.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
  const module={exports:{}};
  new Function('require','module','exports',code)(name=>{
    if(name==='react')return hooks;
    if(name==='../lib/api')return{listChats:async()=>[{id:1,title:'Original',project_id:projectChat?'hub':null}],listProjects:async()=>projectChat?[{id:'hub',name:'Hub'}]:[],getHelp:async()=>({articles:[{title:'Getting started',body:'Choose a workspace.'}]}),getSubscription,renameChat};
    if(name==='../lib/productNavigation')return{sidebarScope:()=> 'chat', secondaryNavigationGroups: []};
    if(name==='./ProductSwitcher')return{default:()=>null};
    if(name==='./ProductView')return{Icon:()=>null};
    if(name==='./ConfirmDialog')return{default:()=>null};
    return require(name);
  },module,module.exports);
  const props={activeSurface:'chat',activeChatId:1,username:'QA',theme:'dark'};
  return{render(){cursor=0;return module.exports.default(props);},load(){effects.filter(Boolean).forEach(effect=>effect());}};
}
test('New appears once as a primary navigation action',()=>{
  const h=harness(async()=>({}));
  const button=find(h.render(),node=>node.type==='button'&&String(node.props.className||'').includes('side-item')&&find(node,child=>child.type==='span'&&child.props.children==='New'));
  assert.ok(button);
  assert.ok(find(button,node=>node.type==='span'&&node.props.children==='New'));
  assert.equal(find(h.render(),node=>node.props.className==='new-chat'),undefined);
});
for(const failure of [false,true])test(`sidebar rename ${failure?'preserves draft on API rejection':'updates only after server success'}`,async()=>{
  const calls=[];
  const h=harness(async(id,title)=>{calls.push({id,title});return failure?{error:'Chat not found'}:{title};});
  const previous=globalThis.window;globalThis.window={setTimeout:()=>1,clearTimeout:()=>{}};
  try{
    h.render();h.load();await tick();
    find(h.render(),node=>node.props['aria-label']==='Rename Original').props.onClick();
    find(h.render(),node=>node.props['aria-label']==='Conversation title').props.onChange({target:{value:' Updated '}});
    find(h.render(),node=>node.type==='form').props.onSubmit({preventDefault(){}});await tick();
    assert.deepEqual(calls,[{id:1,title:'Updated'}]);
    if(failure){assert.equal(find(h.render(),node=>node.props['aria-label']==='Conversation title').props.value,' Updated ');assert.ok(find(h.render(),node=>node.props.role==='alert'));}
    else{assert.ok(find(h.render(),node=>node.props['aria-label']==='Rename Updated'));assert.equal(find(h.render(),node=>node.type==='form'),undefined);}
  }finally{globalThis.window=previous;}
});
test('project conversations expose shared rename and delete controls',async()=>{
  const h=harness(async()=>({}),async()=>({plan:'pro'}),true);
  const previous=globalThis.window;globalThis.window={setTimeout:()=>1,clearTimeout:()=>{}};
  try{
    h.render();h.load();await tick();
    const project=find(h.render(),node=>node.props.className==='project-row');
    assert.equal(project.props['aria-expanded'],false);project.props.onClick();
    assert.ok(find(h.render(),node=>node.props['aria-label']==='Rename Original'));
    assert.ok(find(h.render(),node=>node.props['aria-label']==='Delete Original'));
    find(h.render(),node=>node.props['aria-label']==='Rename Original').props.onClick();
    assert.ok(find(h.render(),node=>node.props['aria-label']==='Conversation title'));
  }finally{globalThis.window=previous;}
});
test('Help is a named modal and Escape closes it',async()=>{
  const h=harness(async()=>({}));
  find(h.render(),node=>node.props.className==='account-row').props.onClick();
  find(h.render(),node=>node.props.className==='help-row').props.onClick();await tick();
  const dialog=find(h.render(),node=>node.props.role==='dialog');
  assert.equal(dialog.props['aria-modal'],'true');
  assert.equal(dialog.props['aria-labelledby'],'sidebar-help-title');
  assert.ok(find(dialog,node=>node.props['aria-label']==='Close Falcon Help'));
  let stopped=false;dialog.props.onKeyDown({key:'Escape',stopPropagation(){stopped=true;}});
  assert.equal(stopped,true);assert.equal(find(h.render(),node=>node.props.role==='dialog'),undefined);
});
for(const unavailable of [false,true])test(`account plan ${unavailable?'is unavailable rather than fabricated Free':'uses persisted subscription'}`,async()=>{
  const h=harness(async()=>({}),async()=>{if(unavailable)throw Error('Offline');return{plan:'max'};});
  const previous=globalThis.window;globalThis.window={setTimeout:()=>1,clearTimeout:()=>{}};
  try{
    h.render();h.load();await tick();
    assert.ok(find(h.render(),node=>node.type==='small'&&node.props.children===(unavailable?'Plan unavailable':'Max')));
    assert.equal(find(h.render(),node=>node.type==='small'&&node.props.children==='Free'),undefined);
  }finally{globalThis.window=previous;}
});
