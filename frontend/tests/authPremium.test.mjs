import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = readFileSync(new URL('../src/components/AuthScreen.tsx', import.meta.url), 'utf8');
const css = readFileSync(new URL('../src/styles/auth-premium.css', import.meta.url), 'utf8');

test('premium auth leads with Google and GitHub social actions', () => {
  assert.match(source, /Continue with Google|Sign up with Google/);
  assert.match(source, /Continue with GitHub/);
  assert.match(source, /getSocialAuthorizationUrl/);
  assert.match(source, /startSocial\("google"\)/);
  assert.match(source, /auth-premium/);
});

test('premium auth CSS defines calm light surfaces and social primary button', () => {
  assert.match(css, /--auth-bg:\s*#f2f1ee/);
  assert.match(css, /\.auth-social-primary/);
  assert.match(css, /\.auth-premium-tabs/);
  assert.match(css, /Instrument Sans/);
  assert.match(css, /Continue with Google|auth-social-primary/);
});
