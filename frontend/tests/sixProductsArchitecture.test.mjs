import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { FALCON_PRODUCTS, isStandaloneProductSurface, isWorkProductSurface } from '../src/lib/products.ts';

const app = readFileSync(new URL('../src/app/App.tsx', import.meta.url), 'utf8');
const chat = readFileSync(new URL('../src/components/ChatView.tsx', import.meta.url), 'utf8');
const workShell = readFileSync(new URL('../src/components/WorkProductView.tsx', import.meta.url), 'utf8');

test('six products are named exactly as specified', () => {
  assert.deepEqual(FALCON_PRODUCTS.map(item => item.label), [
    'Falcon', 'Falcon Code', 'Falcon Work', 'Falcon Finance', 'Falcon News', 'Falcon Maps',
  ]);
});

test('App mounts dedicated shells for Code Work Finance News Maps', () => {
  assert.match(app, /WorkProductView/);
  assert.match(app, /isWorkProductSurface/);
  assert.match(app, /isStandaloneProductSurface/);
  assert.match(app, /CodeView/);
  assert.match(app, /FinanceView/);
  assert.match(app, /NewsView/);
  assert.match(app, /MapsView/);
  assert.doesNotMatch(app, /code-product-switcher" aria-label="Falcon product switcher"/);
});

test('Work product owns its surfaces', () => {
  for (const surface of ['work', 'missions', 'runs', 'live-view', 'decisions', 'proof', 'routines']) {
    assert.equal(isWorkProductSurface(surface), true);
    assert.equal(isStandaloneProductSurface(surface), true);
  }
  assert.match(workShell, /Falcon Work product/);
  assert.match(workShell, /ProductSwitcher/);
  assert.match(workShell, /WORK_PRODUCT_NAV/);
});

test('chat composer no longer hosts Chat\|Work or product rails', () => {
  assert.doesNotMatch(chat, /composer-mode-switch/);
  assert.doesNotMatch(chat, /ProductRail/);
  assert.doesNotMatch(chat, /exploreQuickLinks/);
  assert.doesNotMatch(chat, /setWorkMode/);
});
