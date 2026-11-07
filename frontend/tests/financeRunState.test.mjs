import assert from 'node:assert/strict';
import test from 'node:test';
import { financeRunCanRetry, financeRunIsStopped } from '../src/lib/financeRunState.ts';

test('blocked Finance Work can recover, without treating it as completed', () => {
  assert.equal(financeRunCanRetry({ status: 'blocked' }), true);
  assert.equal(financeRunIsStopped({ status: 'blocked' }), true);
  for (const status of ['completed', 'paused', 'cancelled', 'needs_attention', 'queued', 'running']) {
    assert.equal(financeRunCanRetry({ status }), false);
  }
  assert.equal(financeRunIsStopped({ status: 'running' }), false);
  assert.equal(financeRunCanRetry({ status: 'running', stalled: true }), true);
});

test('Finance retry cannot bypass a future or invalid cooldown', () => {
  const now = Date.parse('2026-10-10T12:00:00Z');
  assert.equal(financeRunCanRetry({ status: 'blocked', retry_after: '2026-10-10T12:01:00Z' }, now), false);
  assert.equal(financeRunCanRetry({ status: 'failed', retry_after: 'invalid' }, now), false);
  assert.equal(financeRunCanRetry({ status: 'blocked', retry_after: '2026-10-10T12:00:00Z' }, now), true);
});
