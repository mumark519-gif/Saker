import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/components/ResearchSteps.tsx', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS, jsx:ts.JsxEmit.ReactJSX}}).outputText;
const module = {exports:{}};
new Function('require','module','exports',compiled)(require,module,module.exports);
const render = run => renderToStaticMarkup(React.createElement(module.exports.default,{run}));
test('legacy research does not invent canonical steps',()=>assert.equal(render({}),''));
test('missing steps have a recovery message',()=>assert.match(render({work_job_id:'r'}), /No persisted execution steps/));
test('persisted steps show real state attempts timestamps and escaped errors',()=>{
  const html=render({work_job_id:'r',steps:[{id:'s',title:'Collect sources',kind:'tool',status:'failed',attempts:2,max_attempts:3,
    verified:false,started_at:'2026-10-02T12:00:00Z',error:'<script>unsafe</script>'}]});
  assert.match(html,/failed · 2 of 3 attempts/);
  assert.match(html,/Step verification not established/);
  assert.match(html,/dateTime="2026-10-02T12:00:00Z"/i);
  assert.doesNotMatch(html,/<script>/);
  assert.match(html,/do not establish final completion Proof/);
});
