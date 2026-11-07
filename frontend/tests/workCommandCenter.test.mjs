import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require=createRequire(import.meta.url);
const source=readFileSync(new URL('../src/components/WorkCommandCenter.tsx',import.meta.url),'utf8');
const compiled=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const module={exports:{}};
const Overview=()=>React.createElement('section',{'aria-label':'Canonical account overview'});
new Function('require','module','exports',compiled)(name=>name==='./WorkOverview'?{default:Overview}:require(name),module,module.exports);
const Center=module.exports.default;
const props={jobs:[],missions:[],loading:false,available:true,busy:false,onOpenRun(){},onNavigate(){}};
const render=overrides=>renderToStaticMarkup(React.createElement(Center,{...props,...overrides}));

test('loading and unavailable parent context cannot invent completed or empty work',()=>{
  assert.match(render({loading:true}),/aria-busy="true"/);
  assert.doesNotMatch(render({loading:true}),/Canonical account overview/);
  assert.match(render({available:false}),/activity is unavailable/);
  assert.doesNotMatch(render({available:false}),/No active|No verified/);
});

test('Command Center uses one canonical account overview rather than a duplicate recent snapshot',()=>{
  const html=render({jobs:[{id:'fake',title:'Model claimed done',status:'completed',proof_available:true}]});
  assert.equal((html.match(/Canonical account overview/g)||[]).length,1);
  assert.doesNotMatch(html,/Model claimed done|Recent verified work|100%/);
});

test('exact Run and all overview destinations retain the guarded parent callbacks',()=>{
  const opened=[],routes=[];
  const tree=Center({...props,busy:true,onOpenRun:id=>opened.push(id),onNavigate:route=>routes.push(route)});
  const children=React.Children.toArray(tree.props.children);
  const overview=children.find(child=>child.type===Overview);
  assert.equal(overview.props.busy,true);
  overview.props.onOpenRun('exact-owned-run');overview.props.onNavigate('proof');
  const controls=children.find(child=>child.props?.className==='work-mission-actions');
  React.Children.toArray(controls.props.children)[0].props.onClick();
  assert.deepEqual(opened,['exact-owned-run']);assert.deepEqual(routes,['proof','live-view']);
});
