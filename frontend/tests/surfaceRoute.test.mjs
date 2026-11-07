import test from 'node:test';
import assert from 'node:assert/strict';
import { billingReturnFromLocation, surfaceFromLocation, surfaceHash } from '../src/lib/surfaceRoute.ts';

test('every supported workspace has a reloadable route', () => {
  for (const surface of ['work', 'missions', 'runs', 'routines', 'live-view', 'decisions', 'proof', 'code', 'finance', 'news', 'maps', 'projects', 'artifacts', 'tasks', 'files', 'connectors', 'settings', 'billing']) {
    assert.equal(surfaceFromLocation({ hash: surfaceHash(surface), search: '' }), surface);
  }
  assert.equal(surfaceHash('chat'), '');
});

test('unknown routes fail safely to chat while Finance run links remain compatible', () => {
  assert.equal(surfaceFromLocation({ hash: '#/unknown', search: '' }), 'chat');
  assert.equal(surfaceFromLocation({ hash: '#/../../work', search: '' }), 'chat');
  assert.equal(surfaceFromLocation({ hash: '', search: '?finance_run=' + 'a'.repeat(32) }), 'finance');
  assert.equal(surfaceFromLocation({ hash: '#oauth_linked=1', search: '' }), 'security');
});

test('billing provider redirects return to Billing without claiming payment success', () => {
  assert.equal(surfaceFromLocation({ pathname: '/billing/success', hash: '', search: '?session_id=opaque' }), 'billing');
  assert.equal(billingReturnFromLocation({ pathname: '/billing/success', hash: '', search: '' }), 'returned');
  assert.equal(billingReturnFromLocation({ pathname: '/billing/cancel', hash: '', search: '' }), 'cancelled');
});
