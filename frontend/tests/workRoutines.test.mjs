import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/components/WorkRoutines.tsx', import.meta.url), 'utf8');
const module = { exports: {} };
const historyModule = { exports: {} };
const compile = source => ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
new Function('require', 'module', 'exports', compile(readFileSync(new URL('../src/components/MissionRunHistory.tsx', import.meta.url), 'utf8')))(id => id === '../lib/api' ? {} : require(id), historyModule, historyModule.exports);
new Function('require', 'module', 'exports', compile(source))(id => id === './MissionRunHistory' ? historyModule.exports : require(id), module, module.exports);
const View = module.exports.default;
const props = { missions: [], loading:false, available:true, busy:false, onConfigure(){}, onOpenRun(){}, onState(){} };
const mission = { id:'scheduled', title:'<Briefing>', objective:'Review data', status:'active', schedule_cron:'0 9 * * *', next_run_at:null, max_scheduled_runs:3, runs:[] };
const render = overrides => renderToStaticMarkup(React.createElement(View,{...props,...overrides}));
test('deadline-only manual Missions remain discoverable for paused policy revision',()=>{
  const html=render({missions:[{...mission,status:'paused',schedule_cron:null,deadline_at:'2030-01-02T09:00:00Z',deadline_elapsed:true}],onEditSchedule(){}});
  assert.match(html,/New-Run admission deadline/);assert.match(html,/Deadline elapsed/);
  assert.match(html,/Edit paused schedule/);assert.match(html,/disabled=""[^>]*>Resume Routine/);
});
test('Routines distinguishes unavailable, pending and bounded empty snapshots', () => {
  assert.match(render({loading:true}), /Loading persisted Routines/);
  assert.doesNotMatch(render({loading:true}), /No scheduled/);
  assert.match(render({available:false,missions:[mission]}), /activity is unavailable/);
  assert.doesNotMatch(render({available:false,missions:[mission]}), /Pause Routine/);
  assert.match(render({}), /No scheduled or event-driven/);
  assert.match(render({}), /bounded batch/);
});
test('Routines exposes persisted triggers without inventing due times or Proof', () => {
  const html = render({missions:[mission, {...mission,id:'manual',title:'Manual only',schedule_cron:null}, {...mission,id:'finance',title:'Condition watch',schedule_cron:null,finance_condition:{alert_id:'alert',max_runs:2},runs:[{job:{id:'failed',goal:'Failure',status:'failed',error:'<failure>',proof_available:false},evaluation:{status:'pending'}}]}]});
  assert.match(html,/&lt;Briefing&gt;/);
  assert.doesNotMatch(html,/Manual only|Invalid Date/);
  assert.match(html,/Not recorded; review schedule or limit/);
  assert.match(html,/Monday=0 through Sunday=6/);
  assert.match(html,/Day-of-month and weekday must both match/);
  assert.match(html,/recurring local timezones are not supported yet/);
  assert.match(html,/Finance condition/);
  assert.match(html,/No completion Proof available/);
  assert.match(html,/&lt;failure&gt;/);
});
test('Routine state and Run callbacks preserve exact persisted identity', () => {
  const calls=[];
  const record={...mission,runs:[{job:{id:'exact',goal:'Open',status:'completed',proof_available:true},evaluation:{status:'pending'}}]};
  const tree=View({...props,missions:[record],onOpenRun:id=>calls.push(id),onState:(m,s)=>calls.push([m.id,s])});
  const walk = node => {
    if (!node || typeof node !== 'object') return;
    if(node.type==='button' && node.props.children==='Pause Routine') node.props.onClick();
    if(node.type==='button' && node.key==='exact') node.props.onClick();
    React.Children.forEach(node.props?.children,walk);
  };
  walk(tree);
  assert.deepEqual(calls,[['scheduled','paused'],'exact']);
  assert.doesNotMatch(render({missions:[{...mission,status:'cancelled'}]}), /Pause Routine|Resume Routine/);
  assert.match(render({missions:[record],busy:true}), /disabled/);
});

test('one-time Missions are discoverable with persisted timezone and consumed-state guidance',()=>{
  const html=render({missions:[{...mission,schedule_cron:null,run_once_at:'2030-01-01T04:00:00+00:00',status:'paused'}]});
  assert.match(html,/Run once:/);
  assert.match(html,/datetime="2030-01-01T04:00:00\+00:00"/i);
  assert.match(html,/Not scheduled while inactive/);
  assert.match(html,/dispatched timestamp cannot be resumed/);
  assert.doesNotMatch(html,/No scheduled|UTC schedule:/);
});

test('persisted scheduler failure is shown without asserting a Run completed',()=>{
  const html=render({missions:[{...mission,schedule_error:{code:'dispatch_failed',due_at:'2030-01-01T04:00:00Z',observed_at:'2030-01-01T04:01:00Z'}}]});
  assert.match(html,/role="alert"/);
  assert.match(html,/Scheduled dispatch failed for 2030-01-01T04:00:00Z/);
  assert.match(html,/pause to stop dispatch/);
  assert.match(html,/No new Run is confirmed/);
});

test('exhausted dispatch disables resume and offers explicit paused schedule review',()=>{
  const record={...mission,status:'paused',schedule_error:{code:'dispatch_failed',due_at:'2030-01-01T04:00:00Z',observed_at:'2030-01-01T04:03:00Z',attempts:3,attempt_limit:3,exhausted:true}};
  const html=render({missions:[record],onEditSchedule(){}});
  assert.match(html,/Automatic dispatch attempts exhausted/);
  assert.match(html,/Failed attempts: 3 \/ 3/);
  assert.match(html,/disabled="">Resume Routine/);
  assert.match(html,/>Edit paused schedule/);
  assert.doesNotMatch(html,/scheduler may retry/);
});
