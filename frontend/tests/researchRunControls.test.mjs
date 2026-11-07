import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/components/ResearchRunControls.tsx', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS, jsx:ts.JsxEmit.ReactJSX}}).outputText;
const module = {exports:{}};
new Function('require', 'module', 'exports', compiled)(id => id.startsWith('../lib/') ? {} : require(id), module, module.exports);
const render = run => renderToStaticMarkup(React.createElement(module.exports.default, {run, onRefresh:async()=>{}}));
test('legacy research has no execution controls', () => assert.equal(render({}), ''));
test('queued canonical research exposes revision and pause but not resume', () => {
  const html = render({id:'r',work_job_id:'r',status:'queued',version:1,plan_revision_allowed:true,search_queries:['evidence']});
  assert.match(html, />Pause Run/);
  assert.match(html, /disabled="">Resume Run/);
  assert.doesNotMatch(html, /disabled="">Save revised plan/);
  assert.match(html, /existing evidence is never overwritten/);
});
test('running research disables revision and settled pause exposes resume', () => {
  assert.match(render({work_job_id:'r',status:'running',version:1,search_queries:['evidence']}), /disabled="">Save revised plan/);
  assert.doesNotMatch(render({work_job_id:'r',status:'paused',version:2}), /disabled="">Resume Run/);
});
test('missing or denied server eligibility disables plan writes even on paused Runs', () => {
  for (const allowed of [undefined, false]) {
    assert.match(render({work_job_id:'r',status:'paused',version:2,plan_revision_allowed:allowed,search_queries:['evidence']}), /disabled="">Save revised plan/);
  }
});
test('failed and blocked Runs offer bounded recovery only without active lease', () => {
  for (const status of ['failed','blocked']) {
    assert.doesNotMatch(render({work_job_id:'r',status}), /disabled="">Recover Run/);
    assert.match(render({work_job_id:'r',status,worker_active:true}), /disabled="">Recover Run/);
  }
});
test('pending pause cannot be requested twice and terminal history cannot be cancelled', () => {
  assert.match(render({work_job_id:'r',status:'running',pause_requested:true}), /disabled="">Pause requested/);
  for (const status of ['completed','cancelled','needs_attention']) assert.match(render({work_job_id:'r',status}), /disabled="">Cancel Run/);
  assert.match(render({work_job_id:'r',status:'running'}), /Cancellation retains history/);
});

test('invalid completion evidence permits refresh but no execution or plan mutation', () => {
  const html = render({work_job_id:'r',status:'needs_attention',version:1,plan_revision_allowed:true,search_queries:['evidence']});
  assert.match(html, /<button>Refresh Run/);
  for (const label of ['Pause Run','Resume Run','Cancel Run','Save revised plan']) {
    assert.match(html, new RegExp('disabled="">' + label));
  }
});
