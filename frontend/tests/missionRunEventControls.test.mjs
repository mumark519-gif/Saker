import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';

const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/components/MissionRunEventControls.tsx', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
const module = { exports: {} };
new Function('require', 'module', 'exports', compiled)(require, module, module.exports);
const Controls = module.exports.default;
const props = { mission: { project_id: 'hub', status: 'active', runs: [{ job: { id: 'own' } }] }, jobs: [
  { id: 'source', project_id: 'hub', title: 'Source company', status: 'pending' },
  { id: 'alien', project_id: 'other', title: 'Other Hub' },
  { id: 'own', project_id: 'hub', title: 'Own Run' },
], sourceId: '', busy: false, onSelect() {}, onSave() {} };
const render = overrides => renderToStaticMarkup(React.createElement(Controls, { ...props, ...overrides }));

test('source choices exclude other Hubs and own Mission Runs; empty cannot save', () => {
  const html = render({});
  assert.match(html, /Source company/);
  assert.doesNotMatch(html, /Other Hub|Own Run|Revoke Run event/);
  assert.match(html, /disabled="">Save Run event/);
});

test('persisted source remains selected when absent from loaded Runs', () => {
  const html = render({ sourceId: 'saved', mission: { ...props.mission, event_subscription: { source_job_id: 'saved' } } });
  assert.match(html, /value="saved" selected=""/);
  assert.match(html, /not in loaded Runs/);
  assert.match(html, /Revoke Run event/);
  assert.match(html, /Revoking does not cancel a Run already queued/);
});

test('historical own Runs remain excluded beyond the embedded Mission snapshot', () => {
  const html = render({
    mission: { ...props.mission, id: 'mission', runs: [] },
    jobs: [
      { id: 'old-own', project_id: 'hub', mission_id: 'mission', title: 'Historical own Run' },
      { id: 'other-mission', project_id: 'hub', mission_id: 'another', title: 'Another Mission source' },
      { id: 'standalone', project_id: 'hub', mission_id: null, title: 'Standalone source' },
      { id: 'foreign', project_id: 'other', mission_id: 'another', title: 'Foreign source' },
    ],
  });
  assert.doesNotMatch(html, /Historical own Run|Foreign source/);
  assert.match(html, /Another Mission source/);
  assert.match(html, /Standalone source/);
});

test('busy and cancelled disable controls while paused subscriptions remain editable', () => {
  assert.match(render({ busy: true }), /<fieldset disabled=""/);
  assert.match(render({ mission: { ...props.mission, status: 'cancelled' } }), /<fieldset disabled=""/);
  assert.doesNotMatch(render({ mission: { ...props.mission, status: 'paused' } }), /<fieldset disabled/);
});

test('selection, save and revoke callbacks preserve exact source identity', () => {
  const calls = [];
  const tree = Controls({ ...props, sourceId: 'source', mission: { ...props.mission, event_subscription: { source_job_id: 'source' } }, onSelect: id => calls.push(['select', id]), onSave: id => calls.push(['save', id]) });
  const children = React.Children.toArray(tree.props.children);
  const label = children.find(child => child.type === 'label');
  const select = React.Children.toArray(label.props.children).find(child => child.type === 'select');
  select.props.onChange({ target: { value: 'new-source' } });
  children.filter(child => child.type === 'button').forEach(button => button.props.onClick());
  assert.deepEqual(calls, [['select', 'new-source'], ['save', 'source'], ['save', null]]);
});
