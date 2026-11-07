import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
const require = createRequire(import.meta.url);
const tick = () => new Promise(resolve => setImmediate(resolve));
function compile(path, resolver) {
  const code = ts.transpileModule(readFileSync(new URL(path, import.meta.url), 'utf8'), {
    compilerOptions: {module:ts.ModuleKind.CommonJS, jsx:ts.JsxEmit.ReactJSX},
  }).outputText;
  const module = {exports:{}};
  new Function('require','module','exports',code)(resolver,module,module.exports);
  return module.exports;
}
function harness(api) {
  const state=[], effects=[], timers=new Map(); let cursor=0, nextTimer=0;
  const hooks = {
    useState(initial) { const i=cursor++; if (!(i in state)) state[i]=initial; return [state[i],value=>{state[i]=typeof value==='function'?value(state[i]):value;}]; },
    useRef(initial) { const i=cursor++; if (!(i in state)) state[i]={current:initial}; return state[i]; },
    useCallback(callback) { return callback; },
    useMemo(callback) { return callback(); },
    useEffect(callback,deps) { const i=cursor++; const old=effects[i]; if (!old || deps.some((value,index)=>value!==old.deps[index])) effects[i]={deps,callback,cleanup:old?.cleanup,pending:true}; },
  };
  const children=new Map();
  const component=compile('../src/components/WorkView.tsx',name=>{
    if (name==='react') return hooks;
    if (name==='../lib/api') return {ApiError:class extends Error {},...api};
    if (['../lib/workPolling','../lib/workSelection','../lib/workStepLabel','../lib/workBudget','../lib/missionRequirements','../lib/workRunLink'].includes(name)) return compile(`../src/lib/${name.split('/').at(-1)}.ts`,require);
    if (name==='../lib/routineSchedule') return {validRunOnceTime:()=>true};
    if (name.startsWith('../lib/')) return {};
    if (name.startsWith('./')) {
      const child=()=>null; child.displayName=name.slice(2); children.set(child.displayName,child); return {default:child};
    }
    return require(name);
  }).default;
  return {
    children,
    clock:{location:{href:'http://localhost/#/runs'},setTimeout(callback,delay){timers.set(++nextTimer,{callback,delay});return nextTimer;},clearTimeout(id){timers.delete(id);}},
    render(view='missions') {cursor=0; const tree=component({view}); effects.forEach(effect=>{if(effect?.pending){effect.pending=false;effect.cleanup?.();effect.cleanup=effect.callback();}});return tree;},
    poll(delay=10000) { const entry=[...timers].find(([,timer])=>timer.delay===delay);assert.ok(entry,'requested poll timer must exist');timers.delete(entry[0]);entry[1].callback(); },
    pendingPolls(delay=10000) {return [...timers.values()].filter(timer=>timer.delay===delay).length;},
    dispose() {effects.forEach(effect=>effect?.cleanup?.());},
  };
}
function find(tree,predicate) {
  if (!React.isValidElement(tree)) return;
  if (predicate(tree)) return tree;
  for (const child of React.Children.toArray(tree.props.children)) {const result=find(child,predicate);if(result)return result;}
}
const mission={id:'mission',project_id:'hub',title:'Persisted Mission',objective:'Inspect',status:'active',runs:[],success_criteria:[]};

test('a linked Run opens by exact ID even when the loaded list is empty',async()=>{
  const id='a'.repeat(32),reads=[];
  const linked={id,status:'paused',kind:'general',artifacts:[],steps:[],events:[]};
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[],listWorkJobs:async()=>[],listWorkMissions:async()=>[],
    getWorkJob:async requested=>{reads.push(requested);return linked;},createWorkJob:()=>assert.fail('Opening must not execute work'),
  });
  h.clock.location.href=`http://localhost/?work_run=${id}#/runs`;
  const previous=globalThis.window;globalThis.window=h.clock;
  try {h.render('runs');await tick();assert.deepEqual(reads,[id]);assert.equal(find(h.render('runs'),node=>node.type===h.children.get('WorkRunControls')).props.job.id,id);}
  finally {h.dispose();globalThis.window=previous;}
});

test('malformed linked Run does not silently fall back to an unrelated loaded Run',async()=>{
  let reads=0;
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[],listWorkJobs:async()=>[{id:'unrelated',status:'paused'}],listWorkMissions:async()=>[],
    getWorkJob:async()=>{reads++;return {id:'unrelated',status:'paused',artifacts:[],steps:[],events:[]};},
  });
  h.clock.location.href='http://localhost/?work_run=bad#/runs';
  const previous=globalThis.window;globalThis.window=h.clock;
  try {h.render('runs');await tick();assert.equal(reads,0);assert.ok(find(h.render('runs'),node=>node.props.role==='alert'));assert.equal(find(h.render('runs'),node=>node.type===h.children.get('WorkRunControls')),undefined);}
  finally {h.dispose();globalThis.window=previous;}
});

test('a late denied linked Run cannot replace feedback after explicit Run selection',async()=>{
  const id='b'.repeat(32);let rejectLink;
  const chosen={id:'chosen',status:'paused',kind:'general',artifacts:[],steps:[],events:[]};
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[],listWorkJobs:async()=>[chosen],listWorkMissions:async()=>[],
    getWorkJob:requested=>requested===id?new Promise((resolve,reject)=>{rejectLink=reject;}):Promise.resolve(chosen),
  });
  h.clock.location.href=`http://localhost/?work_run=${id}#/runs`;
  const previous=globalThis.window;globalThis.window=h.clock;
  try {
    h.render('work');await tick();find(h.render('work'),node=>node.type===h.children.get('WorkCommandCenter')).props.onOpenRun('chosen');await tick();
    rejectLink(Error('Old linked Run denied'));await tick();
    assert.equal(find(h.render('runs'),node=>node.type===h.children.get('WorkRunControls')).props.job.id,'chosen');
    assert.equal(find(h.render('runs'),node=>node.props.role==='alert'),undefined);
  } finally {h.dispose();globalThis.window=previous;}
});

test('a current failed handoff reports an error and retries the exact Run without fallback or execution',async()=>{
  const id='c'.repeat(32),reads=[];let fail=true;
  const linked={id,status:'paused',kind:'general',artifacts:[],steps:[],events:[]};
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[],listWorkJobs:async()=>[{id:'unrelated',status:'paused'}],listWorkMissions:async()=>[],
    getWorkJob:async requested=>{reads.push(requested);if(fail)throw Error('Linked Run unavailable');return linked;},
    createWorkJob:()=>assert.fail('Retry must never create work'),
  });
  h.clock.location.href=`http://localhost/?work_run=${id}#/runs`;
  const previous=globalThis.window;globalThis.window=h.clock;
  try {
    h.render('runs');await tick();assert.ok(find(h.render('runs'),node=>node.props.role==='alert'));
    assert.equal(find(h.render('runs'),node=>node.type===h.children.get('WorkRunControls')),undefined);
    fail=false;find(h.render('runs'),node=>node.type==='button'&&node.props.children==='Retry').props.onClick();await tick();
    assert.deepEqual(reads,[id,id]);assert.equal(find(h.render('runs'),node=>node.type===h.children.get('WorkRunControls')).props.job.id,id);
    assert.equal(find(h.render('runs'),node=>node.props.role==='alert'),undefined);
  } finally {h.dispose();globalThis.window=previous;}
});

test('Mission requirements are not presented as completed outcomes, including empty legacy criteria',async()=>{
  let criteria=[{type:'manual',description:'The result is independently verified.'}];
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[],listWorkJobs:async()=>[],
    listWorkMissions:async()=>[{...mission,success_criteria:criteria}],
  });
  const previous=globalThis.window;globalThis.window=h.clock;
  try {
    h.render();await tick();
    const section=()=>find(h.render(),node=>node.props['aria-label']==='Mission success requirements');
    const text=node=>React.Children.toArray(node?.props?.children).map(child=>React.isValidElement(child)?text(child):String(child)).join(' ');
    assert.match(text(section()),/not a completed result/);
    assert.match(text(section()),/requires review/);
    assert.match(text(section()),/evaluation and Proof/);
    criteria=[];h.poll();await tick();
    assert.match(text(section()),/No success requirements recorded/);
    assert.match(text(section()),/Do not infer verified Mission completion/);
  } finally {h.dispose();globalThis.window=previous;}
});

test('actual WorkView polling discovers remote activity without selecting or executing it',async()=>{
  let jobCalls=0,missionCalls=0;
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[],
    listWorkJobs:async()=>++jobCalls===1?[]:[{id:'remote-run',title:'Remote Run',status:'pending'}],
    listWorkMissions:async()=>++missionCalls===1?[mission]:[{...mission,run_count:1}],
    getWorkJob:()=>assert.fail('activity polling must not select a Run'),
    createWorkJob:()=>assert.fail('activity polling must not execute a Run'),
  });
  const previous=globalThis.window;globalThis.window=h.clock;
  try {
    h.render();await tick();h.render();h.poll();await tick();
    const center=find(h.render('work'),node=>node.type===h.children.get('WorkCommandCenter'));
    assert.equal(center.props.jobs[0].id,'remote-run');assert.equal(center.props.missions[0].run_count,1);
    const runs=h.render('runs');
    assert.ok(find(runs,node=>node.props.className==='work-job-empty'));
  } finally {h.dispose();globalThis.window=previous;}
});

test('actual WorkView rejects an older activity snapshot after a Mission save',async()=>{
  let resolveMissions,missionCalls=0;
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[],listWorkJobs:async()=>[],
    listWorkMissions:()=>++missionCalls===1?Promise.resolve([mission]):new Promise(resolve=>{resolveMissions=resolve;}),
  });
  const previous=globalThis.window;globalThis.window=h.clock;
  try {
    h.render();await tick();h.render();h.poll();
    const control=find(h.render(),node=>node.type===h.children.get('MissionFinanceConditionControls'));
    control.props.onSaved({...mission,title:'Saved condition',status:'paused'});
    resolveMissions([mission]);await tick();
    const updated=find(h.render(),node=>node.type===h.children.get('MissionFinanceConditionControls'));
    assert.equal(updated.props.mission.title,'Saved condition');assert.equal(updated.props.mission.status,'paused');
  } finally {h.dispose();globalThis.window=previous;}
});

test('actual WorkView suppresses old Mission refresh failures after a saved change',async()=>{
  let rejectMissions,missionCalls=0;
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[],listWorkJobs:async()=>[],
    listWorkMissions:()=>++missionCalls===1?Promise.resolve([mission]):new Promise((resolve,reject)=>{rejectMissions=reject;}),
  });
  const previous=globalThis.window;globalThis.window=h.clock;
  try {
    h.render();await tick();h.render();h.poll();
    find(h.render(),node=>node.type===h.children.get('MissionFinanceConditionControls')).props.onSaved({...mission,status:'paused'});
    rejectMissions(Error('Old Mission failure'));await tick();
    assert.equal(find(h.render(),node=>node.props.role==='alert'),undefined);
  } finally {h.dispose();globalThis.window=previous;}
});

test('actual WorkView preserves a newly created Run against an older background list',async()=>{
  let resolveJobs,jobCalls=0;
  const created={id:'created-run',title:'Created Run',status:'paused',artifacts:[]};
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[{id:'hub',name:'Hub'}],
    listWorkJobs:()=>++jobCalls===1?Promise.resolve([]):new Promise(resolve=>{resolveJobs=resolve;}),
    listWorkMissions:async()=>[mission],createWorkJob:async()=>created,runWorkJob:async()=>created,
  });
  const previous=globalThis.window;globalThis.window=h.clock;
  try {
    h.render('work');await tick();h.render('work');h.poll();
    find(h.render('work'),node=>node.props['aria-label']==='Work job goal').props.onChange({target:{value:'Create a controlled Run'}});
    find(h.render('work'),node=>node.type==='button'&&node.props.children==='Start job').props.onClick();await tick();
    resolveJobs([]);await tick();
    const center=find(h.render('work'),node=>node.type===h.children.get('WorkCommandCenter'));
    assert.deepEqual(center.props.jobs.map(job=>job.id),['created-run']);
  } finally {h.dispose();globalThis.window=previous;}
});

test('actual WorkView waits for a pending sibling after refresh failure before retrying',async()=>{
  let resolveMissions,jobCalls=0,missionCalls=0;
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[],
    listWorkJobs:async()=>{if(++jobCalls===2)throw Error('Current Run refresh failed');return [];},
    listWorkMissions:()=>++missionCalls===2?new Promise(resolve=>{resolveMissions=resolve;}):Promise.resolve([mission]),
  });
  const previous=globalThis.window;globalThis.window=h.clock;
  try {
    h.render();await tick();h.render();h.poll();await tick();
    assert.equal(h.pendingPolls(),0);assert.equal(jobCalls,2);assert.equal(missionCalls,2);
    resolveMissions([mission]);await tick();
    assert.equal(h.pendingPolls(),1);
    const alert=find(h.render(),node=>node.props.role==='alert');assert.ok(alert);
    h.poll();await tick();assert.equal(jobCalls,3);assert.equal(missionCalls,3);
    assert.equal(h.pendingPolls(),1);
  } finally {h.dispose();globalThis.window=previous;}
});

test('a delayed selected Run poll cannot undo a successful pause before effect cleanup',async()=>{
  let resolvePoll,reads=0;
  const running={id:'run',title:'Controlled Run',status:'running',kind:'general',artifacts:[],steps:[],events:[],worker_active:false};
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[],listWorkJobs:async()=>[running],listWorkMissions:async()=>[],
    getWorkJob:()=>++reads===1?Promise.resolve(running):new Promise(resolve=>{resolvePoll=resolve;}),
    pauseWorkJob:async()=>({...running,status:'paused'}),
  });
  const previous=globalThis.window;globalThis.window=h.clock;
  try {
    h.render('runs');await tick();h.render('runs');h.poll(2000);
    find(h.render('runs'),node=>node.type===h.children.get('WorkRunControls')).props.onPause();await tick();
    // Resolve before another render: the old effect has not cleaned up yet.
    resolvePoll(running);await tick();
    assert.equal(find(h.render('runs'),node=>node.type===h.children.get('WorkRunControls')).props.job.status,'paused');
  } finally {h.dispose();globalThis.window=previous;}
});

test('a superseded selected Run poll failure cannot replace pause feedback',async()=>{
  let rejectPoll,reads=0;
  const running={id:'run',title:'Controlled Run',status:'running',kind:'general',artifacts:[],steps:[],events:[],worker_active:false};
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[],listWorkJobs:async()=>[running],listWorkMissions:async()=>[],
    getWorkJob:()=>++reads===1?Promise.resolve(running):new Promise((resolve,reject)=>{rejectPoll=reject;}),
    pauseWorkJob:async()=>({...running,status:'paused'}),
  });
  const previous=globalThis.window;globalThis.window=h.clock;
  try {
    h.render('runs');await tick();h.render('runs');h.poll(2000);
    find(h.render('runs'),node=>node.type===h.children.get('WorkRunControls')).props.onPause();await tick();
    rejectPoll(Error('Old Run poll failed'));await tick();
    assert.equal(find(h.render('runs'),node=>node.props.role==='alert'),undefined);
  } finally {h.dispose();globalThis.window=previous;}
});

test('selected Run polling stops during a pending mutation and resumes after an honest failure',async()=>{
  let resolvePoll,rejectPause,reads=0;
  const running={id:'run',title:'Controlled Run',status:'running',kind:'general',artifacts:[],steps:[],events:[],worker_active:false};
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[],listWorkJobs:async()=>[running],listWorkMissions:async()=>[],
    getWorkJob:()=>{reads++;return reads===2?new Promise(resolve=>{resolvePoll=resolve;}):Promise.resolve({...running,checkpoints:reads});},
    pauseWorkJob:()=>new Promise((resolve,reject)=>{rejectPause=reject;}),
  });
  const previous=globalThis.window;globalThis.window=h.clock;
  try {
    h.render('runs');await tick();h.render('runs');h.poll(2000);
    find(h.render('runs'),node=>node.type===h.children.get('WorkRunControls')).props.onPause();
    assert.equal(find(h.render('runs'),node=>node.type===h.children.get('WorkRunControls')).props.busy,true);
    assert.equal(h.pendingPolls(2000),0);
    resolvePoll({...running,checkpoints:999});await tick();
    assert.equal(find(h.render('runs'),node=>node.type===h.children.get('WorkRunControls')).props.job.checkpoints,1);
    rejectPause(Error('Pause was not accepted'));await tick();
    assert.ok(find(h.render('runs'),node=>node.props.role==='alert'));
    assert.equal(h.pendingPolls(2000),1);
    h.poll(2000);await tick();
    const control=find(h.render('runs'),node=>node.type===h.children.get('WorkRunControls'));
    assert.equal(control.props.job.status,'running');assert.equal(control.props.job.checkpoints,3);assert.equal(control.props.busy,false);
  } finally {h.dispose();globalThis.window=previous;}
});

test('Mission creation sends explicit budget limits, clears only after success and shows persisted limits',async()=>{
  const requests=[];let fail=true;
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[{id:'hub',name:'Hub'}],listWorkJobs:async()=>[],listWorkMissions:async()=>[],
    createWorkMission:async(...args)=>{requests.push(args);if(fail)throw Error('Server budget ceiling exceeded');return {...mission,budget:args[7]};},
  });
  const previous=globalThis.window;globalThis.window=h.clock;
  try {
    h.render();await tick();
    find(h.render(),node=>node.props['aria-label']==='Mission title').props.onChange({target:{value:'Bounded Mission'}});
    find(h.render(),node=>node.props['aria-label']==='Mission objective').props.onChange({target:{value:'Inspect controlled data'}});
    find(h.render(),node=>node.props['aria-label']==='Mission deadline').props.onChange({target:{value:'2030-01-02T09:00:00Z'}});
    const editor=()=>find(h.render(),node=>node.type===h.children.get('WorkBudgetControls')&&node.props.scope==='Mission budget');
    editor().props.onChange({max_model_calls:'1',max_tool_calls:'2'});
    find(h.render(),node=>node.type==='button'&&node.props.children==='Create Mission').props.onClick();await tick();
    assert.deepEqual(requests[0][7],{max_model_calls:1,max_tool_calls:2});assert.deepEqual(editor().props.draft,{max_model_calls:'1',max_tool_calls:'2'});
    assert.equal(requests[0][8],'2030-01-02T09:00:00Z');
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Mission deadline').props.value,'2030-01-02T09:00:00Z');
    assert.ok(find(h.render(),node=>node.props.role==='alert'));
    fail=false;find(h.render(),node=>node.type==='button'&&node.props.children==='Create Mission').props.onClick();await tick();
    assert.deepEqual(editor().props.draft,{});
    assert.equal(find(h.render(),node=>node.props['aria-label']==='Mission deadline').props.value,'');
    const persisted=find(h.render(),node=>node.type===h.children.get('ResearchBudget')&&node.props.label==='Mission per-Run limits');
    assert.deepEqual(persisted.props.run.budget,{max_model_calls:1,max_tool_calls:2});
  } finally {h.dispose();globalThis.window=previous;}
});

test('new Run creation submits its separate budget without granting tools and rejects invalid drafts',async()=>{
  const requests=[];
  const created={id:'run',status:'paused',artifacts:[]};
  const h=harness({listWorkSessions:async()=>[],listProjects:async()=>[{id:'hub',name:'Hub'}],listWorkJobs:async()=>[],listWorkMissions:async()=>[],
    createWorkJob:async(...args)=>{requests.push(args);return created;},
    runWorkJob:async()=>created,
  });
  const previous=globalThis.window;globalThis.window=h.clock;
  try {
    h.render('work');await tick();
    find(h.render('work'),node=>node.props['aria-label']==='Work job goal').props.onChange({target:{value:'Controlled task'}});
    const editor=()=>find(h.render('work'),node=>node.type===h.children.get('WorkBudgetControls')&&node.props.scope==='New Run budget');
    editor().props.onChange({max_tool_calls:'0'});
    const invalid=find(h.render('work'),node=>node.type==='button'&&node.props.children==='Start job');assert.equal(invalid.props.disabled,true);
    invalid.props.onClick();await tick();assert.equal(requests.length,0);
    editor().props.onChange({max_tool_calls:'1',max_total_cost_usd:'0.5'});
    find(h.render('work'),node=>node.type==='button'&&node.props.children==='Start job').props.onClick();await tick();
    assert.deepEqual(requests[0].slice(0,4),['hub','Controlled task','general',[]]);
    assert.deepEqual(requests[0][4],{max_tool_calls:1,max_total_cost_usd:0.5});
  } finally {h.dispose();globalThis.window=previous;}
});
