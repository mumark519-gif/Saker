import test from 'node:test';
import assert from 'node:assert/strict';
import { inferComposerPlan } from '../src/lib/composerIntent.ts';

test('a hotel booking selects Work and web search without a mode toggle', () => {
  const plan = inferComposerPlan('Book a hotel in Lahore tomorrow for 2 nights');
  assert.equal(plan.cowork, true);
  assert.equal(plan.web, true);
  assert.match(plan.note, /Work/);
  assert.match(plan.note, /Web search/);
});

test('a named scholarship application selects Work', () => {
  const plan = inferComposerPlan('Apply for the Fulbright scholarship for fall 2027');
  assert.equal(plan.cowork, true);
  assert.equal(plan.web, true);
});

test('a research question selects deep research and web search, not Work', () => {
  const plan = inferComposerPlan('Research the latest evidence on grid storage');
  assert.equal(plan.research, true);
  assert.equal(plan.web, true);
  assert.equal(plan.cowork, false);
  assert.deepEqual(plan.actions, ['Research']);
});

test('ordinary questions stay in chat', () => {
  const plan = inferComposerPlan('What is a hotel booking API?');
  assert.equal(plan.cowork, false);
  assert.equal(plan.web, false);
  assert.equal(plan.note, '');
});
