import test from 'node:test';
import assert from 'node:assert/strict';
import { taskFacts } from '../src/work/panelFacts.ts';

const at = '2026-12-08T00:00:00Z';
const transcript = [
  { id: 'u1', at, type: 'user', text: 'Compare flour prices in Lahore' },
  { id: 't1', at, type: 'tool', tool: 'web_search', label: 'Searched the web', status: 'done',
    sources: [{ title: 'A', url: 'https://a.example' }, { title: 'B', url: 'https://b.example' }] },
  { id: 't2', at, type: 'tool', tool: 'browser', label: 'Used the browser', status: 'error', summary: 'Blocked' },
  { id: 't3', at, type: 'tool', tool: 'web_fetch', label: 'Read a page', status: 'done', sources: [{ title: 'A', url: 'https://a.example' }] },
  { id: 'f1', at, type: 'file', title: 'prices.xlsx', kind: 'xlsx', url: '/x', size: 10 },
  { id: 'a1', at, type: 'approval', tool: 'send_email', label: 'Send the email to Ali', status: 'waiting', params: {} },
];

test('the overview reflects the real task: request, steps, sources, files, problems', () => {
  const f = taskFacts(transcript, { status: 'running', waiting: null });
  assert.equal(f.request, 'Compare flour prices in Lahore');
  assert.equal(f.done, 2);
  assert.equal(f.sources.length, 2);  // the same page counts once
  assert.equal(f.files.length, 1);
  assert.equal(f.problems.length, 1);
  assert.equal(f.headline, 'Thinking');
});

test('waiting for an approval says so and points at it', () => {
  const f = taskFacts(transcript, { status: 'waiting_approval', waiting: { kind: 'approval', entry: 'a1' } });
  assert.equal(f.headline, 'Waiting for you');
  assert.equal(f.waitingEntry.label, 'Send the email to Ali');
});

test('a running step is shown as what Saker is doing now', () => {
  const live = [...transcript.slice(0, 1), { id: 't9', at, type: 'tool', tool: 'browser', label: 'Opening bbc.com', status: 'running' }];
  assert.equal(taskFacts(live, { status: 'running', waiting: null }).headline, 'Opening bbc.com');
  assert.equal(taskFacts(live, { status: 'completed', waiting: null }).headline, 'Done');
});
