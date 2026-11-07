import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/components/ResearchBudget.tsx', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const module = {exports:{}};
new Function('require','module','exports',compiled)(require,module,module.exports);
const render = run => renderToStaticMarkup(React.createElement(module.exports.default,{run}));
test('Work reuses persisted budget evidence without claiming missing cost is zero', () => {
  const html = renderToStaticMarkup(React.createElement(module.exports.default,{label:'Work Run budget',run:{work_job_id:'work',budget:{max_tool_calls:5,max_total_cost_usd:10},consumed:{tool_calls:4,warned_limits:['max_tool_calls']}}}));
  assert.match(html,/aria-label="Work Run budget"/);
  assert.match(html,/4 \/ 5/);
  assert.match(html,/Not recorded \/ 10/);
  assert.match(html,/not measured invoices/);
});
test('legacy and unavailable budgets do not invent usage',()=>{
  assert.equal(render({}), '');
  assert.match(render({work_job_id:'r'}), /Run limits are unavailable/);
});
test('persisted reservations show threshold and explain unmetered charges',()=>{
  const html=render({work_job_id:'r',budget:{max_tool_calls:10,max_model_cost_usd:2,max_runtime_seconds:600},consumed:{tool_calls:8,model_cost_usd:0.5}});
  assert.match(html,/8 \/ 10/);
  assert.match(html,/Approaching or at this limit/);
  assert.match(html,/0.5 \/ 2/);
  assert.match(html,/600 seconds/);
  assert.match(html,/not measured invoices/);
  assert.match(html,/unmetered charges/);
});
test('missing and invalid counters are never presented as measured zero cost',()=>{
  const html=render({work_job_id:'r',budget:{max_model_cost_usd:2,max_tool_calls:NaN},consumed:{model_cost_usd:Infinity}});
  assert.match(html,/Not recorded \/ 2/);
  assert.doesNotMatch(html,/NaN|Infinity|Tool invocations/);
});
