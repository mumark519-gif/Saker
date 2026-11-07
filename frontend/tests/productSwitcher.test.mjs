import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import ts from 'typescript';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { secondaryNavigationGroups, sidebarScope } from '../src/lib/productNavigation.ts';
import { FALCON_PRODUCTS } from '../src/lib/products.ts';
const require = createRequire(import.meta.url);
const source = readFileSync(new URL('../src/components/Sidebar.tsx', import.meta.url), 'utf8');
const switcherSource = readFileSync(new URL('../src/components/ProductSwitcher.tsx', import.meta.url), 'utf8');
const module = { exports: {} };
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
const Icon = () => null;
const ProductSwitcher = ({ currentSurface }) => React.createElement('div', {
  'aria-label': 'Switch Falcon product',
  'data-current': currentSurface,
}, FALCON_PRODUCTS.map(product => React.createElement('button', {
  key: product.id, role: 'menuitem', type: 'button',
}, product.label)));
new Function('require', 'module', 'exports', code)(name => {
  if (name === '../lib/api') return {};
  if (name === '../lib/productNavigation') return { sidebarScope, secondaryNavigationGroups };
  if (name === './ProductSwitcher') return { default: ProductSwitcher };
  if (name === './ProductView') return { Icon };
  if (name === './ConfirmDialog') return { default: () => null };
  return require(name);
}, module, module.exports);

test('main navigation contains exactly New, Projects, Library and Customize', () => {
  const html = renderToStaticMarkup(React.createElement(module.exports.default, {
    activeSurface: 'projects', activeChatId: null, refreshKey: 0, username: 'fixture', theme: 'dark',
    onNavigate() {}, onSelectChat() {}, onNewChat() {}, onLoggedOut() {}, onThemeChange() {}, onSearch() {},
  }));
  const main = html.match(/<nav class="side-primary main-navigation"[\s\S]*?<\/nav>/)?.[0];
  assert.ok(main, 'The primary navigation must render');
  for (const label of ['New', 'Projects', 'Library', 'Customize']) assert.match(main, new RegExp(`>${label}<`));
  assert.doesNotMatch(main, />More</);
  assert.equal((main.match(/class="side-item/g) || []).length, 4);
  assert.doesNotMatch(main, /Work|Co-work|Code|Finance|News|Maps|Notifications/);
  assert.equal((main.match(/aria-current="page"/g) || []).length, 1);
});

test('logo product switcher lists all six Falcon products', () => {
  assert.deepEqual(FALCON_PRODUCTS.map(item => item.label), [
    'Falcon', 'Falcon Code', 'Falcon Work', 'Falcon Finance', 'Falcon News', 'Falcon Maps',
  ]);
  assert.match(source, /ProductSwitcher/);
  assert.match(switcherSource, /FALCON_PRODUCTS/);
  const html = renderToStaticMarkup(React.createElement(module.exports.default, {
    activeSurface: 'chat', activeChatId: null, refreshKey: 0, username: 'fixture', theme: 'dark',
    onNavigate() {}, onSelectChat() {}, onNewChat() {}, onLoggedOut() {}, onThemeChange() {}, onSearch() {},
  }));
  assert.match(html, /aria-label="Switch Falcon product"/);
  for (const label of FALCON_PRODUCTS.map(item => item.label)) assert.match(html, new RegExp(label));
});

test('More stays closed; products stay outside primary nav and account', () => {
  const html = renderToStaticMarkup(React.createElement(module.exports.default, {
    activeSurface: 'chat', activeChatId: null, refreshKey: 0, username: 'fixture', theme: 'dark',
    onNavigate() {}, onSelectChat() {}, onNewChat() {}, onLoggedOut() {}, onThemeChange() {}, onSearch() {},
  }));
  assert.doesNotMatch(html, /id="sidebar-more-navigation"/);
  assert.match(html, /aria-label="More Falcon destinations"/);
  assert.match(source, /secondaryNavigationGroups/);
  const main = html.match(/<nav class="side-primary main-navigation"[\s\S]*?<\/nav>/)?.[0];
  assert.ok(main);
  assert.doesNotMatch(main, /Co-work|Finance|News|Maps|Notifications/);
  assert.doesNotMatch(source, /accountNavigate\("work"\)/);
  assert.doesNotMatch(source, /accountNavigate\("code"\)/);
  assert.doesNotMatch(source, /accountNavigate\("agents"\)/);
  assert.match(source, /accountNavigate\("settings"\)/);
});

test('notification navigation stays inside More instead of occupying the sidebar',()=>{
  for(const activeSurface of ['chat','work','code','finance','news','maps','notifications']){
    const html=renderToStaticMarkup(React.createElement(module.exports.default,{
      activeSurface,activeChatId:null,refreshKey:0,username:'fixture',theme:'dark',
      onNavigate(){},onSelectChat(){},onNewChat(){},onLoggedOut(){},onThemeChange(){},onSearch(){},
    }));
    assert.equal((html.match(/aria-label="Open notifications"/g)||[]).length,0);
    assert.doesNotMatch(html, /id="sidebar-more-navigation"/);
    assert.match(html, /aria-label="More Falcon destinations"/);
    assert.match(source, /secondaryNavigationGroups/);
  }
});
