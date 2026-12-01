import test from 'node:test';
import assert from 'node:assert/strict';
import { expireCurrentSession } from '../src/lib/authExpiration.ts';

test('a rejected current token expires the session', () => {
  let expired = 0;
  assert.equal(expireCurrentSession('old-token', 'old-token', () => { expired += 1; }), true);
  assert.equal(expired, 1);
});

test('an old request cannot log out a newer session or an anonymous login attempt', () => {
  let expired = 0;
  const expire = () => { expired += 1; };
  assert.equal(expireCurrentSession('old-token', 'new-token', expire), false);
  assert.equal(expireCurrentSession(null, 'new-token', expire), false);
  assert.equal(expired, 0);
});
