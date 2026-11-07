import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = readFileSync(new URL('../src/app/App.tsx', import.meta.url), 'utf8');

test('Code Runs and Connectors keep an explicit return bridge to Falcon Code', () => {
  assert.match(source, /codeBridge/);
  assert.match(source, /setCodeBridge\(true\)/);
  assert.match(source, /next === "runs" \|\| next === "connectors"/);
  assert.match(source, /Return to Falcon Code/);
  assert.match(source, /navigate\("code"\)/);
  assert.match(source, /code-bridge-switcher/);
});
