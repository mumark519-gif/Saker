import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const foundation = readFileSync(new URL('../src/styles/foundation.css', import.meta.url), 'utf8');
const product = readFileSync(new URL('../src/styles/claude-product.css', import.meta.url), 'utf8');
const main = readFileSync(new URL('../src/main.tsx', import.meta.url), 'utf8');

test('dark theme uses Claude warm gray ladder and clay accent', () => {
  assert.match(foundation, /--bg:\s*#1f1f1e/);
  assert.match(foundation, /--panel:\s*#2c2c2a/);
  assert.match(foundation, /--text:\s*#f8f8f6/);
  assert.match(foundation, /--muted:\s*#c2c0b6/);
  assert.match(foundation, /--accent:\s*#d97757/);
  assert.match(foundation, /--plan:\s*#827dbd/);
});

test('light theme uses Claude ivory canvas', () => {
  assert.match(foundation, /data-theme="light"/);
  assert.match(foundation, /--bg:\s*#faf9f5/);
});

test('broader product chrome stylesheet is loaded', () => {
  assert.match(main, /claude-product\.css/);
  assert.match(product, /\.connector-card/);
  assert.match(product, /\.skill-card/);
  assert.match(product, /\.customize-layout/);
  assert.match(product, /--falcon-clay/);
});
