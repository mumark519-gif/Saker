import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require=createRequire(import.meta.url);
const code=ts.transpileModule(readFileSync(new URL('../src/components/CodeWorkspace.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const tick=()=>new Promise(done=>setImmediate(done));
const budgetModule={exports:{}};
new Function('exports',ts.transpileModule(readFileSync(new URL('../src/lib/workBudget.ts',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText)(budgetModule.exports);
function harness(api) {
  const state=[],effects=[],callbacks=[];let cursor=0;
  const hooks={useState(initial){const i=cursor++;if(!(i in state))state[i]=initial;return[state[i],value=>{state[i]=typeof value==='function'?value(state[i]):value;}];},useRef(initial){const i=cursor++;if(!(i in state))state[i]={current:initial};return state[i];},useCallback(fn,deps){const i=cursor++;const old=callbacks[i];if(!old||deps.some((value,index)=>value!==old.deps[index]))callbacks[i]={deps,fn};return callbacks[i].fn;},useEffect(callback,deps){const i=cursor++;const old=effects[i];if(!old||deps.some((value,index)=>value!==old.deps[index])){old?.cleanup?.();effects[i]={deps,cleanup:callback()};}}};
  const module={exports:{}};
  new Function('require','module','exports',code)(name=>name==='react'?hooks:name==='../lib/api'?{ApiError:Error,...api}:name==='../lib/workBudget'?budgetModule.exports:name==='./WorkBudgetControls'?{default:()=>null}:name==='./ConfirmDialog'?{default:()=>null}:name==='../lib/draftUnload'?{protectDraftUnload:()=>()=>{}}:require(name),module,module.exports);
  return {parseCommand:module.exports.parseCodeCommand,render(){cursor=0;return module.exports.default({onOpenChat(){}});},dispose(){effects.forEach(effect=>effect?.cleanup?.());}};
}
function find(tree,predicate){if(!React.isValidElement(tree))return;if(predicate(tree))return tree;for(const child of React.Children.toArray(tree.props.children)){const result=find(child,predicate);if(result)return result;}}

const workspaceApi={listProjects:async()=>[{id:'a',name:'Project A'}],getCodeWorkspace:async()=>({revision:1,file_count:1,capabilities:{terminal:true}}),getCodeTree:async()=>({entries:[{type:'file',path:'app.py'}]}),listCodeProposals:async()=>[],runWorkJob:async id=>({id,status:'created'})};
test('Code terminal fails closed when server execution configuration is absent or disabled',async()=>{
  const previousWindow=globalThis.window;globalThis.window={};
  try {
    for(const terminal of [undefined,false,'true']) {
      let calls=0;
      const h=harness({...workspaceApi,getCodeWorkspace:async()=>({revision:1,file_count:1,capabilities:{terminal}}),executeCodeCommand:async()=>{calls++;return{};}});
      try {
        await ready(h);input(h,'Command','pytest -q');
        const run=button(h,'Confirm & run');assert.equal(run.props.disabled,true);
        await run.props.onClick();await tick();assert.equal(calls,0);
        assert.match(renderToStaticMarkup(h.render()),/Terminal execution is disabled/);
      } finally {h.dispose();}
    }
  } finally {if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;}
});
test('Code budget controls prevent invalid admission and retain explicit limits after failure',async()=>{
  const previousWindow=globalThis.window;globalThis.window={};const calls=[];let fail=true;
  const h=harness({...workspaceApi,createWorkJob:async(...args)=>{calls.push(args);if(fail)throw Error('Budget rejected');return{id:'b'.repeat(32),status:'created'};}});
  const controls=()=>find(h.render(),node=>node.props.scope==='Coding job budget');
  try {
    await ready(h);input(h,'Coding job objective','Fix tests');
    controls().props.onChange({max_runtime_seconds:'NaN'});
    assert.equal(button(h,'Create coding job').props.disabled,true);
    button(h,'Create coding job').props.onClick();await tick();assert.equal(calls.length,0);
    controls().props.onChange({max_runtime_seconds:'120',max_model_calls:'1'});
    button(h,'Create coding job').props.onClick();await tick();
    assert.deepEqual(calls[0][4],{max_runtime_seconds:120,max_model_calls:1});
    assert.deepEqual(controls().props.draft,{max_runtime_seconds:'120',max_model_calls:'1'});
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Coding job objective').props.value,'Fix tests');
    fail=false;button(h,'Create coding job').props.onClick();await tick();
    assert.equal(calls.length,2);assert.deepEqual(calls[1][4],calls[0][4]);
  } finally {h.dispose();if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;}
});
async function ready(h){h.render();await tick();h.render();await tick();}
function input(h,label,value){find(h.render(),node=>node.props['aria-label']===label).props.onChange({target:{value}});}
function button(h,label){return find(h.render(),node=>node.type==='button'&&node.props.children===label);}

test('Code stages multiple source files into one proposal and preserves drafts on failure',async()=>{
  const previousWindow=globalThis.window;globalThis.window={};
  const calls=[];let fail=true;
  const h=harness({...workspaceApi,getCodeFile:async()=>({path:'app.py',content:'saved source',revision:1}),
    createCodeProposal:async(...args)=>{calls.push(args);if(fail)throw Error('Proposal unavailable');return{id:'batch',status:'pending'};},
    getCodeProposal:async()=>({id:'batch',title:'Batch',status:'pending',base_revision:1,changes:[]})});
  try {
    await ready(h);button(h,'app.py').props.onClick();await tick();
    input(h,'Source editor','edited source');button(h,'Stage source').props.onClick();
    input(h,'New source file path','new.py');input(h,'Source editor','new source');button(h,'Stage source').props.onClick();
    assert.match(renderToStaticMarkup(h.render()),/2 staged source changes/);
    button(h,'app.py').props.onClick();await tick();
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Source editor').props.value,'saved source');
    assert.match(renderToStaticMarkup(h.render()),/2 staged source changes/);
    button(h,'Propose staged changes').props.onClick();await tick();
    assert.match(renderToStaticMarkup(h.render()),/Proposal unavailable/);
    assert.match(renderToStaticMarkup(h.render()),/2 staged source changes/);
    assert.deepEqual(calls[0],['a','Edit 2 source files',1,[
      {operation:'edit',path:'app.py',content:'edited source'},
      {operation:'create',path:'new.py',content:'new source'}]]);
    fail=false;button(h,'Propose staged changes').props.onClick();await tick();
    assert.equal(calls.length,2);assert.doesNotMatch(renderToStaticMarkup(h.render()),/staged source changes/);
    assert.match(renderToStaticMarkup(h.render()),/Proposal pending/);
  } finally {h.dispose();if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;}
});

test('Code staged source can be reopened and replaced without duplicating the file or losing empty content',async()=>{
  const previousWindow=globalThis.window;globalThis.window={};const calls=[];
  const h=harness({...workspaceApi,getCodeFile:async()=>({path:'app.py',content:'saved',revision:1}),
    createCodeProposal:async(...args)=>{calls.push(args);return{id:'batch'};},getCodeProposal:async()=>({id:'batch',status:'pending',changes:[]})});
  try {
    await ready(h);button(h,'app.py').props.onClick();await tick();input(h,'Source editor','first draft');button(h,'Stage source').props.onClick();
    find(h.render(),node=>node.props['aria-label']==='Edit staged app.py').props.onClick();
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Source editor').props.value,'first draft');
    input(h,'Source editor','');button(h,'Stage source').props.onClick();
    assert.match(renderToStaticMarkup(h.render()),/1 staged source changes/);
    find(h.render(),node=>node.props['aria-label']==='Edit staged app.py').props.onClick();
    button(h,'Stage source').props.onClick();
    button(h,'Propose staged changes').props.onClick();await tick();
    assert.deepEqual(calls[0][3],[{operation:'edit',path:'app.py',content:''}]);
  } finally {h.dispose();if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;}
});

test('Code refresh marks staged drafts stale without deleting them or submitting against a newer revision',async()=>{
  const previousWindow=globalThis.window;globalThis.window={};let revision=1;let calls=0;
  const h=harness({...workspaceApi,getCodeWorkspace:async()=>({revision,file_count:1,capabilities:{}}),createCodeProposal:async()=>{calls++;}});
  try {
    await ready(h);input(h,'New source file path','new.py');input(h,'Source editor','draft');button(h,'Stage source').props.onClick();
    revision=2;button(h,'Refresh').props.onClick();await tick();
    assert.equal(button(h,'Propose staged changes').props.disabled,true);
    button(h,'Propose staged changes').props.onClick();await tick();assert.equal(calls,0);
    assert.match(renderToStaticMarkup(h.render()),/Source changed since staging/);
    assert.match(renderToStaticMarkup(h.render()),/create new.py/);
    find(h.render(),node=>node.props['aria-label']==='Remove staged new.py').props.onClick();
    input(h,'New source file path','fresh.py');input(h,'Source editor','fresh draft');button(h,'Stage source').props.onClick();
    assert.match(renderToStaticMarkup(h.render()),/revision 2/);
    assert.equal(button(h,'Propose staged changes').props.disabled,false);
  } finally {h.dispose();if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;}
});

test('Code batch does not silently omit newer unstaged editor changes',async()=>{
  const previousWindow=globalThis.window;globalThis.window={};let calls=0;
  const h=harness({...workspaceApi,createCodeProposal:async()=>{calls++;}});
  try {
    await ready(h);input(h,'New source file path','new.py');input(h,'Source editor','staged');button(h,'Stage source').props.onClick();
    find(h.render(),node=>node.props['aria-label']==='Edit staged new.py').props.onClick();
    input(h,'Source editor','newer unstaged');button(h,'Propose staged changes').props.onClick();await tick();
    assert.equal(calls,0);assert.match(renderToStaticMarkup(h.render()),/newer edits have not been included/);
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Source editor').props.value,'newer unstaged');
    assert.match(renderToStaticMarkup(h.render()),/1 staged source changes/);
  } finally {h.dispose();if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;}
});

test('Code rename and deletion join one saved-source batch without content substitution',async()=>{
  const previousWindow=globalThis.window;globalThis.window={};const calls=[];
  const h=harness({...workspaceApi,getCodeTree:async()=>({entries:[{type:'file',path:'app.py'},{type:'file',path:'old.py'}]}),
    getCodeFile:async(_id,path)=>({path,content:'saved source',revision:1}),
    createCodeProposal:async(...args)=>{calls.push(args);return{id:'batch'};},getCodeProposal:async()=>({id:'batch',status:'pending',changes:[]})});
  try {
    await ready(h);button(h,'app.py').props.onClick();await tick();input(h,'Rename source destination','renamed.py');
    button(h,'Stage rename').props.onClick();
    assert.match(renderToStaticMarkup(h.render()),/rename app.py → renamed.py/);
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Edit staged app.py'),undefined);
    button(h,'app.py').props.onClick();await tick();button(h,'Stage deletion').props.onClick();
    assert.match(renderToStaticMarkup(h.render()),/overlaps a staged change/);
    button(h,'old.py').props.onClick();await tick();button(h,'Stage deletion').props.onClick();
    assert.match(renderToStaticMarkup(h.render()),/2 staged source changes/);
    button(h,'Propose staged changes').props.onClick();await tick();
    assert.deepEqual(calls[0][3],[{operation:'rename',path:'app.py',new_path:'renamed.py'},{operation:'delete',path:'old.py'}]);
  } finally {h.dispose();if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;}
});

test('Code retains opened source revision across refresh and cannot rebase an old draft silently',async()=>{
  const previousWindow=globalThis.window;globalThis.window={};let revision=1;const calls=[];
  const h=harness({...workspaceApi,getCodeWorkspace:async()=>({revision,file_count:1,capabilities:{}}),
    getCodeFile:async()=>({path:'app.py',content:`source ${revision}`,revision}),
    createCodeProposal:async(...args)=>{calls.push(args);return{id:'p'};},getCodeProposal:async()=>({id:'p',status:'pending',changes:[]})});
  try {
    await ready(h);button(h,'app.py').props.onClick();await tick();input(h,'Source editor','old draft');
    revision=2;button(h,'Refresh').props.onClick();await tick();
    assert.match(renderToStaticMarkup(h.render()),/Opened revision 1/);
    button(h,'Propose change').props.onClick();button(h,'Stage source').props.onClick();
    input(h,'Rename source destination','renamed.py');button(h,'Propose rename').props.onClick();button(h,'Stage rename').props.onClick();
    button(h,'Propose deletion').props.onClick();button(h,'Stage deletion').props.onClick();await tick();
    assert.equal(calls.length,0);assert.doesNotMatch(renderToStaticMarkup(h.render()),/staged source changes/);
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Source editor').props.value,'old draft');
    assert.match(renderToStaticMarkup(h.render()),/Source changed since this file was opened/);
    input(h,'Source editor','source 1');input(h,'Rename source destination','');
    button(h,'Reload source').props.onClick();await tick();
    assert.match(renderToStaticMarkup(h.render()),/Opened revision 2/);
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Source editor').props.value,'source 2');
    input(h,'Source editor','current draft');button(h,'Stage source').props.onClick();button(h,'Propose staged changes').props.onClick();await tick();
    assert.equal(calls.length,1);assert.equal(calls[0][2],2);
    assert.deepEqual(calls[0][3],[{operation:'edit',path:'app.py',content:'current draft'}]);
  } finally {h.dispose();if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;}
});

test('Code refuses source responses without a valid revision instead of inventing freshness',async()=>{
  for (const revision of [undefined,null,-1,'1',1.5]) {
    const h=harness({...workspaceApi,getCodeFile:async()=>({path:'app.py',content:'unverified',revision})});
    try {
      await ready(h);button(h,'app.py').props.onClick();await tick();
      assert.match(renderToStaticMarkup(h.render()),/Source response has no valid revision/);
      assert.equal(find(h.render(),node=>node.props['aria-label']==='Source editor').props.value,'');
      assert.equal(button(h,'Reload source'),undefined);
    } finally {h.dispose();}
  }
});

test('Code creates one durable coding job with only explicit project grants and preserves newer objectives',async()=>{
  const previousWindow=globalThis.window;globalThis.window={};const calls=[];let finish;
  const created={id:'a'.repeat(32),goal:'Fix login',status:'created'};
  const h=harness({...workspaceApi,createWorkJob:(...args)=>{calls.push(args);return new Promise(resolve=>{finish=resolve;});},runWorkJob:async()=>created});
  try {
    await ready(h);input(h,'Coding job objective','Fix login');
    find(h.render(),node=>node.props['aria-label']==='Grant read_repo').props.onChange({target:{checked:true}});
    const create=button(h,'Create coding job').props.onClick;create();create();
    assert.deepEqual(calls,[['a','Fix login','coding_v1',['read_repo'],undefined]]);
    input(h,'Coding job objective','Next objective');
    finish(created);await tick();await tick();
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Coding job objective').props.value,'Next objective');
    assert.match(renderToStaticMarkup(h.render()),/Durable Run · created/);
    assert.doesNotMatch(renderToStaticMarkup(h.render()),/Verified completion proof is available/);
  } finally {h.dispose();if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;}
});

test('Code coding-job failure preserves the objective and permits an explicit retry without default permissions',async()=>{
  const previousWindow=globalThis.window;globalThis.window={};const calls=[];let fail=true;
  const h=harness({...workspaceApi,createWorkJob:async(...args)=>{calls.push(args);if(fail)throw Error('Paid plan required');return{id:'a'.repeat(32),goal:args[1],status:'created'};}});
  try {
    await ready(h);input(h,'Coding job objective','Build feature');button(h,'Create coding job').props.onClick();await tick();
    assert.match(renderToStaticMarkup(h.render()),/Paid plan required/);
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Coding job objective').props.value,'Build feature');
    assert.equal(button(h,'Create coding job').props.disabled,false);
    fail=false;button(h,'Create coding job').props.onClick();await tick();
    assert.equal(calls.length,2);assert.deepEqual(calls[1],['a','Build feature','coding_v1',[],undefined]);
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Coding job objective').props.value,'');
  } finally {h.dispose();if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;}
});

test('Code command parser preserves quoted paths, literal values and bounded argv without shell expansion',()=>{
  const {parseCommand}=harness({});
  assert.deepEqual(parseCommand('python "tests/test with spaces.py" --label=\'two words\''),['python','tests/test with spaces.py','--label=two words']);
  assert.deepEqual(parseCommand(String.raw`pytest 'tests\windows path.py' tests\other.py`),['pytest',String.raw`tests\windows path.py`,String.raw`tests\other.py`]);
  assert.deepEqual(parseCommand('pytest "literal $HOME;*.py"'),['pytest','literal $HOME;*.py']);
  assert.deepEqual(parseCommand(String.raw`pytest tests/test\ file.py "say \"hello\""`),['pytest','tests/test file.py','say "hello"']);
  assert.deepEqual(parseCommand('  \t '),[]);
  for(const value of ['pytest "open','pytest ""','pytest a; npm test','pytest a | node b','pytest a\nnode b','pytest \u0000',`pytest ${'a'.repeat(1001)}`,Array(33).fill('arg').join(' '),'a'.repeat(32769)]) assert.throws(()=>parseCommand(value));
});

test('Code command passes quoted arguments to the API and rejects malformed syntax before admission',async()=>{
  const commands=[];
  const h=harness({...workspaceApi,executeCodeCommand:async(_id,argv)=>{commands.push(argv);return{status:'completed',exit_code:0,executable:'pytest',stdout:'ran'};}});
  try {
    await ready(h);input(h,'Command','pytest "tests/test with spaces.py"');button(h,'Confirm & run').props.onClick();await tick();
    assert.deepEqual(commands,[['pytest','tests/test with spaces.py']]);
    input(h,'Command','pytest "unclosed');button(h,'Confirm & run').props.onClick();await tick();
    assert.equal(commands.length,1);assert.match(renderToStaticMarkup(h.render()),/Close the quoted/);
    assert.equal(button(h,'Confirm & run').props.disabled,false);
  } finally {h.dispose();}
});

test('Code command admission is single-flight before rerender and failure permits retry',async()=>{
  const replies=[];
  const h=harness({...workspaceApi,executeCodeCommand:()=>new Promise((resolve,reject)=>replies.push({resolve,reject}))});
  try {
    await ready(h);input(h,'Command','npm test');
    const run=button(h,'Confirm & run').props.onClick;run();run();
    assert.equal(replies.length,1);
    replies[0].reject(Error('Command unavailable'));await tick();
    assert.match(renderToStaticMarkup(h.render()),/Command unavailable/);
    run();assert.equal(replies.length,2);
    replies[1].resolve({status:'completed',exit_code:1,executable:'npm',stdout:'actual command output',stderr:'actual failure details',stdout_truncated:true,stderr_truncated:true});await tick();
    assert.match(renderToStaticMarkup(h.render()),/actual command output/);
    assert.match(renderToStaticMarkup(h.render()),/actual failure details/);
    assert.match(renderToStaticMarkup(h.render()),/Standard output was truncated/);
    assert.match(renderToStaticMarkup(h.render()),/Standard error was truncated/);
    assert.match(renderToStaticMarkup(h.render()),/Process exited · exit 1/);
    assert.match(renderToStaticMarkup(h.render()),/not independent verification/);
    assert.doesNotMatch(renderToStaticMarkup(h.render()),/Command unavailable/);
  } finally {h.dispose();}
});

test('opening Code source preserves edits made while the file response is pending',async()=>{
  const previousWindow=globalThis.window;globalThis.window={};
  let finish;let calls=0;
  const h=harness({...workspaceApi,getCodeFile:()=>{calls++;return new Promise(resolve=>{finish=resolve;});}});
  try {
    await ready(h);const open=button(h,'app.py').props.onClick;open();open();assert.equal(calls,1);
    input(h,'Source editor','new draft');input(h,'Source editor','');input(h,'Source editor','new draft');
    finish({path:'app.py',content:'server source',revision:1});await tick();
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Source editor').props.value,'new draft');
    assert.match(renderToStaticMarkup(h.render()),/newer editor draft was preserved/);
  } finally {h.dispose();if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;}
});

test('Code project creation preserves a newer name draft and prevents duplicate creation',async()=>{
  let finish;let calls=0;
  const h=harness({...workspaceApi,createProject:()=>{calls++;return new Promise(resolve=>{finish=resolve;});}});
  try {
    await ready(h);input(h,'New Code project name','Submitted');
    const create=button(h,'Create project').props.onClick;create();create();assert.equal(calls,1);
    input(h,'New Code project name','Next project');finish({id:'created',name:'Submitted'});await tick();
    assert.equal(find(h.render(),node=>node.props['aria-label']==='New Code project name').props.value,'Next project');
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Code project').props.value,'created');
  } finally {h.dispose();}
});

test('late Code command response after disposal does not publish output',async()=>{
  let finish;
  const h=harness({...workspaceApi,executeCodeCommand:()=>new Promise(resolve=>{finish=resolve;})});
  await ready(h);input(h,'Command','npm test');button(h,'Confirm & run').props.onClick();
  h.dispose();finish({status:'completed',exit_code:0,executable:'npm',stdout:'late command output'});await tick();
  assert.doesNotMatch(renderToStaticMarkup(h.render()),/late command output/);
});

test('late Code project creation does not discard a newer source draft',async()=>{
  const previousWindow=globalThis.window;globalThis.window={};let finish;
  const h=harness({...workspaceApi,createProject:()=>new Promise(resolve=>{finish=resolve;})});
  try {
    await ready(h);input(h,'New Code project name','Created project');button(h,'Create project').props.onClick();
    input(h,'Source editor','keep this source');finish({id:'created',name:'Created project'});await tick();
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Code project').props.value,'a');
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Source editor').props.value,'keep this source');
    assert.match(renderToStaticMarkup(h.render()),/Project created/);
  } finally {h.dispose();if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;}
});

test('Code import is single-flight through detail loading and preserves a created proposal on detail failure',async()=>{
  let finishImport,failDetail;let calls=0;
  const h=harness({...workspaceApi,
    importGitHubCode:()=>{calls++;return new Promise(resolve=>{finishImport=resolve;});},
    getCodeProposal:()=>new Promise((_resolve,reject)=>{failDetail=reject;})});
  try {
    await ready(h);input(h,'GitHub repository','owner/repo');
    const run=button(h,'Create import proposal').props.onClick;run();run();assert.equal(calls,1);
    finishImport({id:'imported',title:'Imported source',status:'pending',change_count:1});await tick();
    run();assert.equal(calls,1);
    failDetail(Error('Details unavailable'));await tick();
    assert.match(renderToStaticMarkup(h.render()),/Imported source/);
    assert.match(renderToStaticMarkup(h.render()),/Details unavailable/);
    assert.equal(button(h,'Create import proposal').props.disabled,false);
  } finally {h.dispose();}
});

test('Code proposal decision is single-flight and preserves a draft typed during acceptance',async()=>{
  const previousWindow=globalThis.window;globalThis.window={};
  let finish;let calls=0;
  const proposal={id:'p',title:'Reviewed proposal',status:'pending',change_count:1,changes:[]};
  const h=harness({...workspaceApi,listCodeProposals:async()=>[proposal],getCodeProposal:async()=>proposal,
    decideCodeProposal:()=>{calls++;return new Promise(resolve=>{finish=resolve;});}});
  try {
    await ready(h);
    find(h.render(),node=>node.type==='button'&&React.Children.toArray(node.props.children).some(child=>React.isValidElement(child)&&child.type==='strong'&&child.props.children==='Reviewed proposal')).props.onClick();await tick();
    const accept=button(h,'Accept reviewed changes').props.onClick;accept();accept();assert.equal(calls,1);
    input(h,'Source editor','draft while applying');
    finish({});await tick();
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Source editor').props.value,'draft while applying');
  } finally {h.dispose();if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;}
});

test('Code rename proposal targets saved source once and preserves a newer destination draft',async()=>{
  const previousWindow=globalThis.window;globalThis.window={};let finish;const calls=[];
  const h=harness({...workspaceApi,getCodeFile:async()=>({path:'app.py',content:'saved source',revision:1}),
    createCodeProposal:(_id,title,revision,changes)=>{calls.push({title,revision,changes});return new Promise(resolve=>{finish=resolve;});},
    getCodeProposal:async()=>({id:'rename',title:'Rename app.py',status:'pending',change_count:1,changes:[{operation:'rename',path:'app.py',new_path:'renamed.py'}]})});
  try {
    await ready(h);button(h,'app.py').props.onClick();await tick();
    input(h,'Rename source destination','renamed.py');const propose=button(h,'Propose rename').props.onClick;
    propose();propose();assert.equal(calls.length,1);
    assert.deepEqual(calls[0],{title:'Rename app.py to renamed.py',revision:1,changes:[{operation:'rename',path:'app.py',new_path:'renamed.py'}]});
    input(h,'Rename source destination','next-name.py');
    finish({id:'rename',title:'Rename app.py',status:'pending',change_count:1});await tick();
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Rename source destination').props.value,'next-name.py');
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Source editor').props.value,'saved source');
    assert.match(renderToStaticMarkup(h.render()),/Nothing changes until you review and accept/);
  } finally {h.dispose();if(previousWindow===undefined)delete globalThis.window;else globalThis.window=previousWindow;}
});

test('Code deletion proposal leaves source intact and failure permits retry without content substitution',async()=>{
  const calls=[];const replies=[];
  const h=harness({...workspaceApi,getCodeFile:async()=>({path:'app.py',content:'saved source',revision:1}),
    createCodeProposal:(_id,_title,_revision,changes)=>{calls.push(changes);return new Promise((resolve,reject)=>replies.push({resolve,reject}));},
    getCodeProposal:async()=>({id:'delete',title:'Delete app.py',status:'pending',change_count:1,changes:[{operation:'delete',path:'app.py'}]})});
  try {
    await ready(h);button(h,'app.py').props.onClick();await tick();const propose=button(h,'Propose deletion').props.onClick;
    propose();propose();assert.deepEqual(calls,[[{operation:'delete',path:'app.py'}]]);
    replies[0].reject(Error('Deletion proposal rejected'));await tick();
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Source editor').props.value,'saved source');
    assert.match(renderToStaticMarkup(h.render()),/Deletion proposal rejected/);
    propose();assert.equal(calls.length,2);replies[1].resolve({id:'delete',title:'Delete app.py',status:'pending',change_count:1});await tick();
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Source editor').props.value,'saved source');
    assert.doesNotMatch(renderToStaticMarkup(h.render()),/Deletion proposal rejected/);
  } finally {h.dispose();}
});

test('Code search keeps the latest result and ignores responses after unmount',async()=>{
  const replies=[];
  const h=harness({listProjects:async()=>[{id:'a',name:'Project A'}],
    getCodeWorkspace:async()=>({revision:1,file_count:0,capabilities:{}}),
    getCodeTree:async()=>({entries:[]}),listCodeProposals:async()=>[],
    searchCode:()=>new Promise(resolve=>replies.push(resolve))});
  try {
    h.render();await tick();h.render();await tick();
    const run=query=>{
      find(h.render(),node=>node.props['aria-label']==='Search source').props.onChange({target:{value:query}});
      find(h.render(),node=>node.type==='button'&&node.props.children==='Find').props.onClick();
    };
    run('old');run('new');
    replies[1]({matches:[{path:'new.py',line:1,text:'new result'}]});await tick();
    replies[0]({matches:[{path:'old.py',line:1,text:'old result'}]});await tick();
    assert.match(renderToStaticMarkup(h.render()),/new result/);
    assert.doesNotMatch(renderToStaticMarkup(h.render()),/old result/);
    run('late');h.dispose();replies[2]({matches:[{path:'late.py',line:1,text:'late result'}]});await tick();
    assert.doesNotMatch(renderToStaticMarkup(h.render()),/late result/);
  } finally {h.dispose();}
});

test('Code search distinguishes pending empty failed and truncated snapshots',async()=>{
  const replies=[];
  const h=harness({...workspaceApi,searchCode:()=>new Promise((resolve,reject)=>replies.push({resolve,reject}))});
  try {
    await ready(h);input(h,'Search source','missing');button(h,'Find').props.onClick();
    assert.match(renderToStaticMarkup(h.render()),/Searching source/);
    assert.doesNotMatch(renderToStaticMarkup(h.render()),/No matches/);
    replies[0].resolve({matches:[],revision:1,truncated:false});await tick();
    assert.match(renderToStaticMarkup(h.render()),/No matches for “missing”/);
    assert.equal(button(h,'app.py'),undefined);
    button(h,'Find').props.onClick();replies[1].reject(Error('Search rejected'));await tick();
    assert.match(renderToStaticMarkup(h.render()),/Search unavailable/);
    assert.doesNotMatch(renderToStaticMarkup(h.render()),/No matches/);
    button(h,'Find').props.onClick();replies[2].resolve({matches:[{path:'app.py',line:1,text:'partial match'}],revision:0,truncated:true});await tick();
    const html=renderToStaticMarkup(h.render());
    assert.match(html,/Search results are truncated/);assert.match(html,/Snapshot revision 0/);assert.match(html,/Source changed since this search/);
    assert.doesNotMatch(html,/Search rejected/);
  } finally {h.dispose();}
});

test('editing Code search input invalidates a pending result before another search is submitted',async()=>{
  let finish;
  const h=harness({...workspaceApi,searchCode:()=>new Promise(resolve=>{finish=resolve;})});
  try {
    await ready(h);input(h,'Search source','old');button(h,'Find').props.onClick();input(h,'Search source','new');
    finish({matches:[{path:'old.py',line:1,text:'superseded result'}],revision:1,truncated:true});await tick();
    assert.doesNotMatch(renderToStaticMarkup(h.render()),/superseded result|Search results are truncated|Searching source/);
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Search source').props.value,'new');
  } finally {h.dispose();}
});

test('Code review exposes persisted operation identity and revision without inventing verification',async()=>{
  const proposal={id:'review',title:'Move source',status:'accepted',base_revision:2,applied_revision:3,stale:false,change_count:1,
    changes:[{operation:'rename',path:'old.py',new_path:'new.py',diff:'',added_lines:0,removed_lines:0}]};
  const h=harness({...workspaceApi,listCodeProposals:async()=>[proposal],getCodeProposal:async()=>proposal});
  try {
    await ready(h);
    find(h.render(),node=>node.type==='button'&&React.Children.toArray(node.props.children).some(child=>React.isValidElement(child)&&child.type==='strong'&&child.props.children==='Move source')).props.onClick();await tick();
    const html=renderToStaticMarkup(h.render());
    assert.match(html,/Proposal accepted · reviewed revision 2 · applied revision 3/);
    assert.match(html,/rename old.py → new.py/);
    assert.match(html,/0 added · 0 removed/);
    assert.match(html,/No content diff; review the file operation above/);
    assert.match(html,/does not establish that tests or builds passed/);
    assert.equal(button(h,'Accept reviewed changes'),undefined);
  } finally {h.dispose();}
});

test('Code refreshed workspace makes an open pending proposal stale before acceptance',async()=>{
  let revision=1,calls=0;
  const proposal={id:'p',title:'Old revision',status:'pending',base_revision:1,stale:false,change_count:1,changes:[]};
  const h=harness({...workspaceApi,getCodeWorkspace:async()=>({revision,file_count:1,capabilities:{}}),
    listCodeProposals:async()=>[proposal],getCodeProposal:async()=>proposal,decideCodeProposal:async()=>{calls++;}});
  try {
    await ready(h);
    find(h.render(),node=>node.type==='button'&&React.Children.toArray(node.props.children).some(child=>React.isValidElement(child)&&child.type==='strong'&&child.props.children==='Old revision')).props.onClick();await tick();
    assert.equal(Boolean(button(h,'Accept reviewed changes').props.disabled),false);
    revision=2;button(h,'Refresh').props.onClick();await tick();
    assert.equal(button(h,'Accept reviewed changes').props.disabled,true);
    assert.match(renderToStaticMarkup(h.render()),/workspace changed since review/);
    button(h,'Accept reviewed changes').props.onClick();await tick();assert.equal(calls,0);
    assert.equal(Boolean(button(h,'Reject').props.disabled),false);
  } finally {h.dispose();}
});

test('Code refresh synchronizes a decided review without dropping diff or reopening terminal state',async()=>{
  const detail={id:'p',title:'Review source',status:'pending',base_revision:1,stale:false,change_count:1,
    changes:[{operation:'edit',path:'main.py',diff:'retained reviewed diff'}]};
  let status='pending';
  const h=harness({...workspaceApi,listCodeProposals:async()=>[{...detail,status,changes:undefined}],getCodeProposal:async()=>detail});
  try {
    await ready(h);
    find(h.render(),node=>node.type==='button'&&React.Children.toArray(node.props.children).some(child=>React.isValidElement(child)&&child.type==='strong'&&child.props.children==='Review source')).props.onClick();await tick();
    assert.ok(button(h,'Accept reviewed changes'));
    status='rejected';button(h,'Refresh').props.onClick();await tick();
    assert.equal(button(h,'Accept reviewed changes'),undefined);
    assert.equal(button(h,'Reject'),undefined);
    assert.match(renderToStaticMarkup(h.render()),/Proposal rejected/);
    assert.match(renderToStaticMarkup(h.render()),/retained reviewed diff/);
    status='pending';button(h,'Refresh').props.onClick();await tick();
    assert.equal(button(h,'Accept reviewed changes'),undefined);
    assert.match(renderToStaticMarkup(h.render()),/Proposal rejected/);
  } finally {h.dispose();}
});

test('Code proposal inspection keeps the latest selection',async()=>{
  const replies=[];
  const proposals=[{id:'old',title:'Old proposal',status:'pending',change_count:1},{id:'new',title:'New proposal',status:'pending',change_count:1}];
  const h=harness({listProjects:async()=>[{id:'a',name:'Project A'}],
    getCodeWorkspace:async()=>({revision:1,file_count:0,capabilities:{}}),
    getCodeTree:async()=>({entries:[]}),listCodeProposals:async()=>proposals,
    getCodeProposal:()=>new Promise(resolve=>replies.push(resolve))});
  try {
    h.render();await tick();h.render();await tick();
    const inspect=title=>find(h.render(),node=>node.type==='button'&&React.Children.toArray(node.props.children).some(child=>React.isValidElement(child)&&child.type==='strong'&&child.props.children===title)).props.onClick();
    inspect('Old proposal');inspect('New proposal');
    replies[1]({...proposals[1],changes:[{operation:'edit',path:'new.py',diff:'latest diff'}]});await tick();
    replies[0]({...proposals[0],changes:[{operation:'edit',path:'old.py',diff:'obsolete diff'}]});await tick();
    assert.match(renderToStaticMarkup(h.render()),/latest diff/);
    assert.doesNotMatch(renderToStaticMarkup(h.render()),/obsolete diff/);
  } finally {h.dispose();}
});

test('Code catalog retry synchronizes active project and displays its workspace',async()=>{
  let calls=0;const workspaces=[];
  const h=harness({listProjects:async()=>{if(++calls===1)throw Error('Catalog unavailable');return[{id:'recovered',name:'Recovered project'}];},
    getCodeWorkspace:async id=>{workspaces.push(id);return{revision:7,file_count:1,capabilities:{}};},
    getCodeTree:async()=>({entries:[{type:'file',path:'app.py'}]}),listCodeProposals:async()=>[]});
  try {
    h.render();await tick();
    const failed=h.render();assert.match(renderToStaticMarkup(failed),/Catalog unavailable/);
    find(failed,node=>node.type==='button'&&node.props.children==='Retry').props.onClick();
    await tick();h.render();await tick();
    assert.deepEqual(workspaces,['recovered']);
    const html=renderToStaticMarkup(h.render());assert.match(html,/Revision 7/);assert.match(html,/app.py/);assert.doesNotMatch(html,/Catalog unavailable/);
  } finally {h.dispose();}
});

test('Code catalog response after unmount cannot select a project',async()=>{
  let finish;
  const h=harness({listProjects:()=>new Promise(resolve=>{finish=resolve;})});
  h.render();h.dispose();finish([{id:'late',name:'Late project'}]);await tick();
  assert.doesNotMatch(renderToStaticMarkup(h.render()),/Late project/);
});

test('older Code refresh cannot overwrite a newer revision or publish after unmount',async()=>{
  const replies=[];
  const h=harness({listProjects:async()=>[{id:'a',name:'Project A'}],
    getCodeWorkspace:()=>new Promise(resolve=>replies.push(resolve)),
    getCodeTree:async()=>({entries:[]}),listCodeProposals:async()=>[]});
  try {
    h.render();await tick();h.render();await tick();
    find(h.render(),node=>node.type==='button'&&node.props.children==='Refresh').props.onClick();
    replies[1]({revision:9,file_count:0,capabilities:{}});await tick();
    assert.match(renderToStaticMarkup(h.render()),/Revision 9/);
    replies[0]({revision:3,file_count:0,capabilities:{}});await tick();
    assert.match(renderToStaticMarkup(h.render()),/Revision 9/);
    find(h.render(),node=>node.type==='button'&&node.props.children==='Refresh').props.onClick();
    h.dispose();replies[2]({revision:12,file_count:0,capabilities:{}});await tick();
    assert.match(renderToStaticMarkup(h.render()),/Revision 9/);
  } finally {h.dispose();}
});
