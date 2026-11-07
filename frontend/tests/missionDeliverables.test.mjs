import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require = createRequire(import.meta.url);
function compile(path, loader = require) {
  const source = readFileSync(new URL(path, import.meta.url), 'utf8');
  const compiled = ts.transpileModule(source, {compilerOptions:{target:ts.ScriptTarget.ES2020,module:ts.ModuleKind.CommonJS, jsx:ts.JsxEmit.ReactJSX}}).outputText;
  const module = {exports:{}};
  new Function('require','module','exports',compiled)(loader,module,module.exports);
  return module.exports;
}
const helper = compile('../src/lib/missionRequirements.ts');
const Controls = compile('../src/components/MissionDeliverableControls.tsx', name => name === '../lib/missionRequirements' ? helper : require(name)).default;

test('typed requirements preserve both requested formats and independent/manual rules', () => {
  assert.deepEqual(helper.buildMissionRequirements('  Explain assumptions  \n\nCheck sources\r\n',true,['report','spreadsheet','report']), [
    {type:'run_verified'}, {type:'deliverable_kind',kind:'report'}, {type:'deliverable_kind',kind:'spreadsheet'},
    'Explain assumptions','Check sources',
  ]);
  assert.deepEqual(helper.buildMissionRequirements('',false,['presentation']), [{type:'deliverable_kind',kind:'presentation'}]);
});
test('empty, unavailable and over-limit requirements fail without truncation', () => {
  assert.throws(() => helper.buildMissionRequirements('',false,[]), /Choose/);
  for (const kind of ['pdf','code','unrecognized']) assert.throws(() => helper.buildMissionRequirements('',true,[kind]), /not available/);
  assert.equal(helper.buildMissionRequirements(Array(18).fill('Review').join('\n'),true,['report']).length,20);
  assert.throws(() => helper.buildMissionRequirements(Array(19).fill('Review').join('\n'),true,['report']), /at most 20/);
});
test('accessible selectors show persisted draft choices and honest availability', () => {
  const html = renderToStaticMarkup(React.createElement(Controls,{selected:['report','spreadsheet'],busy:true,onChange(){}}));
  assert.match(html, /<legend>Required Deliverables<\/legend>/);
  assert.match(html, /fieldset disabled/);
  assert.equal((html.match(/checked=""/g)||[]).length,2);
  assert.equal((html.match(/type="checkbox"/g)||[]).length,6);
  assert.match(html, /PDF and code-bundle generation are not available/);
  assert.match(html, /does not publish a website/);
  assert.match(html, /budgets still apply/);
});
test('selection callbacks add and remove exact kinds while preserving other choices', () => {
  const results = [];
  const tree = Controls({selected:['report'],busy:false,onChange:next => results.push(next)});
  const labels = tree.props.children[1];
  labels[3].props.children[0].props.onChange({target:{checked:true}});
  labels[1].props.children[0].props.onChange({target:{checked:false}});
  assert.deepEqual(results,[['report','spreadsheet'],[]]);
});

test('real API client serializes typed Mission requirements with Hub and schedule unchanged', async () => {
  const source = readFileSync(new URL('../src/lib/api.ts',import.meta.url),'utf8').replaceAll('import.meta','({env:{}})');
  const compiled = ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2020,module:ts.ModuleKind.CommonJS}}).outputText;
  const module = {exports:{}};
  const requests = [];
  new Function('require','module','exports','localStorage','fetch',compiled)(
    () => ({}),module,module.exports,{getItem(){return 'test-session-token';}},async (url,init) => {
      requests.push({url,init}); return {ok:true,status:201,json:async()=>({id:'saved-mission'})};
    },
  );
  const criteria = helper.buildMissionRequirements('Explain assumptions',true,['report','spreadsheet']);
  const result = await module.exports.createWorkMission('hub','Research pack','Prepare company research',criteria,'0 9 * * *',3);
  assert.equal(result.id,'saved-mission');
  assert.equal(requests.length,1);
  assert.equal(requests[0].url,'/api/v1/work/missions');
  assert.equal(requests[0].init.method,'POST');
  assert.equal(requests[0].init.headers.get('Authorization'),'Bearer test-session-token');
  assert.deepEqual(JSON.parse(requests[0].init.body),{
    project_id:'hub',title:'Research pack',objective:'Prepare company research',success_criteria:criteria,
    schedule_cron:'0 9 * * *',max_scheduled_runs:3,
  });
});
