import test from 'node:test';
import assert from 'node:assert/strict';
import { secondaryNavigationGroups, sidebarScope } from '../src/lib/productNavigation.ts';
import { FALCON_PRODUCTS, isStandaloneProductSurface } from '../src/lib/products.ts';

test('each product has a focused sidebar scope', () => {
  assert.equal(sidebarScope('chat'), 'chat');
  for (const surface of [
    'work', 'missions', 'runs', 'live-view', 'decisions', 'proof', 'tasks',
    'code', 'api', 'finance', 'news', 'maps', 'settings', 'projects', 'artifacts',
  ]) assert.equal(sidebarScope(surface), 'secondary');
});

test('Falcon AI More keeps platform routes without duplicating the six products', () => {
  const routes = secondaryNavigationGroups.flatMap(group => group.items.map(item => item.id));
  assert.equal(new Set(routes).size, routes.length);
  for (const route of [
    'research', 'agents', 'skills', 'connectors', 'plugins', 'notifications',
    'billing', 'usage', 'security', 'settings', 'api', 'workspace', 'admin',
  ]) assert.ok(routes.includes(route), `Missing secondary route: ${route}`);
  for (const product of FALCON_PRODUCTS.map(item => item.surface)) {
    assert.equal(routes.includes(product), false, `${product} belongs in the logo switcher`);
  }
  assert.deepEqual(secondaryNavigationGroups.map(group => group.name), [
    'Research & knowledge', 'Build & connect', 'Manage',
  ]);
});

test('standalone product shells cover Code Work Finance News Maps', () => {
  for (const surface of ['code', 'work', 'missions', 'runs', 'finance', 'news', 'maps']) {
    assert.equal(isStandaloneProductSurface(surface), true);
  }
  assert.equal(isStandaloneProductSurface('chat'), false);
  assert.equal(isStandaloneProductSurface('settings'), false);
});
