import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

test('the Android-app marker is the same file in Saker Work and Saker Code', () => {
  const work = readFileSync(new URL('../src/lib/storeApp.ts', import.meta.url), 'utf8');
  const code = readFileSync(new URL('../../../code/apps/web/src/lib/storeApp.ts', import.meta.url), 'utf8');
  assert.equal(work, code);
});

test('both sites publish the same Android app verification', () => {
  const work = JSON.parse(readFileSync(new URL('../public/.well-known/assetlinks.json', import.meta.url), 'utf8'));
  const code = JSON.parse(readFileSync(new URL('../../../code/apps/web/public/.well-known/assetlinks.json', import.meta.url), 'utf8'));
  assert.deepEqual(work, code);
  assert.equal(work[0].target.package_name, 'llc.saker.app');
  assert.ok(work[0].target.sha256_cert_fingerprints.every(f => /^([0-9A-F]{2}:){31}[0-9A-F]{2}$/.test(f)));
});
