import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';

const require = createRequire(import.meta.url);

function compile(path) {
  const code = ts.transpileModule(readFileSync(new URL(path, import.meta.url), 'utf8'), {
    compilerOptions: {module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX},
  }).outputText;
  const module = {exports: {}};
  new Function('require', 'module', 'exports', code)(name => {
    if (name === 'react') return React;
    if (name === '../lib/api') return {};
    return require(name);
  }, module, module.exports);
  return module.exports.default;
}

const WorkRunStatus = compile('../src/components/WorkRunStatus.tsx');

function text(tree) {
  if (tree == null || typeof tree === 'boolean') return '';
  if (typeof tree === 'string' || typeof tree === 'number') return String(tree);
  if (Array.isArray(tree)) return tree.map(text).join('');
  if (React.isValidElement(tree)) return text(tree.props.children);
  return '';
}

const cases = [
  [{status: 'waiting_approval', lifecycle: 'awaiting_approval'}, 'Awaiting your Decision'],
  [{status: 'blocked', lifecycle: 'awaiting_input', error: 'missing fields'}, 'Awaiting required input'],
  [{status: 'running', lifecycle: 'recovering', pause_requested: true, worker_active: false}, 'Recovering from an interrupted worker'],
  [{status: 'paused', lifecycle: 'paused'}, 'Paused at a durable checkpoint'],
  [{status: 'completed', lifecycle: 'completed'}, 'Completed. Independent verification'],
  [{status: 'failed', lifecycle: 'failed'}, 'Failed or blocked'],
  [{status: 'blocked', lifecycle: 'failed'}, 'Failed or blocked'],
  [{status: 'cancelled', lifecycle: 'cancelled'}, 'Cancelled. No further execution'],
  [{status: 'needs_attention', lifecycle: 'partially_completed'}, 'completion evidence could not be validated'],
  [{status: 'pending', lifecycle: 'queued', worker_active: false, execution_service: {status: 'available'}}, 'Queued.'],
];

for (const [job, snippet] of cases) {
  test(`WorkRunStatus renders ${job.lifecycle || job.status}`, () => {
    const tree = WorkRunStatus({job});
    assert.ok(tree, `expected status copy for ${JSON.stringify(job)}`);
    assert.match(text(tree), new RegExp(snippet, 'i'));
  });
}
