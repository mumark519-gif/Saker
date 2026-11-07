import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const css = readFileSync(new URL('../src/styles/surfaces-premium.css', import.meta.url), 'utf8');
const code = readFileSync(new URL('../src/components/CodeWorkspace.tsx', import.meta.url), 'utf8');
const finance = readFileSync(new URL('../src/components/FinanceMarkets.tsx', import.meta.url), 'utf8');
const news = readFileSync(new URL('../src/components/NewsView.tsx', import.meta.url), 'utf8');
const maps = readFileSync(new URL('../src/components/MapsView.tsx', import.meta.url), 'utf8');
const work = readFileSync(new URL('../src/components/WorkOverview.tsx', import.meta.url), 'utf8');
const main = readFileSync(new URL('../src/main.tsx', import.meta.url), 'utf8');

test('premium surfaces stylesheet is loaded', () => {
  assert.match(main, /surfaces-premium\.css/);
  assert.match(css, /\.code-ide/);
  assert.match(css, /\.finance-sparkline/);
  assert.match(css, /\.news-workspace/);
  assert.match(css, /\.maps-stage/);
});

test('Code exposes IDE frame with activity rail and status bar', () => {
  assert.match(code, /code-ide/);
  assert.match(code, /code-activity-rail/);
  assert.match(code, /code-status-bar/);
  assert.match(code, /Explorer/);
});

test('Finance renders quote header and sparkline from provider points', () => {
  assert.match(finance, /finance-quote-header/);
  assert.match(finance, /finance-sparkline/);
  assert.match(finance, /sparkline/);
});

test('News uses Bloomberg-style workspace with investigation desk', () => {
  assert.match(news, /news-workspace/);
  assert.match(news, /Investigation desk/);
});

test('Maps uses map-first stage layout', () => {
  assert.match(maps, /maps-stage/);
  assert.match(maps, /Live route stage/);
});

test('Work command board leads with Work copy', () => {
  assert.match(work, /<h2>Work<\/h2>|Work<\/h2>/);
  assert.match(work, /Describe the outcome once/);
});
