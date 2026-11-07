import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { secondaryNavigationGroups } from '../src/lib/productNavigation.ts';

const chat = readFileSync(new URL('../src/components/ChatView.tsx', import.meta.url), 'utf8');

test('product shortcuts are not defined in Falcon AI More navigation', () => {
  const routes = secondaryNavigationGroups.flatMap(group => group.items.map(item => item.id));
  for (const product of ['finance', 'news', 'maps', 'work', 'code']) {
    assert.equal(routes.includes(product), false, `${product} must use the logo product switcher`);
  }
});

test('chat three-dot menu has conversation and account actions without product shortcuts', () => {
  assert.doesNotMatch(chat, /exploreQuickLinks/);
  assert.doesNotMatch(chat, /Explore Finance, News and Maps/);
  assert.doesNotMatch(chat, /ProductRail/);
  assert.doesNotMatch(chat, /composer-mode-switch/);
  assert.match(chat, /Conversation and account options/);
  assert.match(chat, /Private \/ Incognito/);
  assert.match(chat, /Help/);
  assert.match(chat, /onNavigate\("settings"\)/);
  assert.doesNotMatch(chat, /home-actions/);
});
