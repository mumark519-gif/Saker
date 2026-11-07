import test from 'node:test';
import assert from 'node:assert/strict';
import { browserDecisionDetails, canApproveBrowserAction } from '../src/lib/browserDecision.ts';

test('approval deadline is shown and expired or malformed deadlines cannot authorize', () => {
  const action = { status: 'awaiting_approval', action_type: 'submit_form', target_url: 'https://example.com/',
    payload: { fields: {} }, approval_expires_at: '2026-10-01T12:30:00Z' };
  assert.equal(canApproveBrowserAction(action, Date.parse('2026-10-01T12:29:59Z')), true);
  assert.equal(canApproveBrowserAction(action, Date.parse('2026-10-01T12:30:00Z')), false);
  assert.equal(canApproveBrowserAction({ ...action, approval_expires_at: 'invalid' }), false);
  const details = browserDecisionDetails(action);
  assert.ok(details.find(item => item.label === 'Approval expires'));
  assert.ok(details.find(item => item.label === 'Fields' && item.value === 'No field values'));
});

test('browser approval exposes persisted form destination, method and every field', () => {
  const details = browserDecisionDetails({
    action_type: 'submit_form', target_url: 'https://supplier.example/order',
    payload: { method: 'post', fields: { quantity: '3', sku: 'A-14' } },
  });
  assert.deepEqual(details, [
    { label: 'Action', value: 'submit form' },
    { label: 'Destination', value: 'https://supplier.example/order' },
    { label: 'Method', value: 'POST' },
    { label: 'Field: quantity', value: '3' },
    { label: 'Field: sku', value: 'A-14' },
  ]);
});

test('browser approval identifies the interactive control and pressed key', () => {
  const click = browserDecisionDetails({ action_type: 'click', target_url: 'https://supplier.example/',
    payload: { target_element: { ref: 'e4', tag: 'button', name: 'Buy now' } } });
  assert.deepEqual(click.at(-1), { label: 'Control', value: 'Buy now (button, e4)' });
  const press = browserDecisionDetails({ action_type: 'press', target_url: 'https://supplier.example/',
    payload: { key: 'Enter' } });
  assert.deepEqual(press.at(-1), { label: 'Key', value: 'Enter' });
});

test('unavailable stored values block approval and show recovery instructions, not an empty form', () => {
  const action = { action_type: 'submit_form', status: 'awaiting_approval',
    target_url: 'https://supplier.example/order', payload: { method: 'post' },
    payload_error: 'Stored form values could not be restored; reject this action and prepare it again' };
  assert.equal(canApproveBrowserAction(action), false);
  const details = browserDecisionDetails(action);
  assert.deepEqual(details.at(-1), { label: 'Values unavailable', value: action.payload_error });
  assert.equal(details.some(detail => detail.value === 'No field values'), false);
  assert.equal(canApproveBrowserAction({ ...action, payload_error: null }), true);
  assert.equal(canApproveBrowserAction({ ...action, payload_error: null, status: 'rejected' }), false);
});
