import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {FALCON_PRODUCTS} from '../src/lib/products.ts';

const require=createRequire(import.meta.url);
const source=readFileSync(new URL('../src/components/CodeView.tsx',import.meta.url),'utf8');
const compiled=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const Workspace=()=>React.createElement('div',{'aria-label':'Canonical workspace fixture'});
const ProductSwitcher=({currentSurface,onNavigate})=>(
  React.createElement('div',{'aria-label':'Switch Falcon product'},
    FALCON_PRODUCTS.map(product=>React.createElement('button',{
      key:product.id,type:'button',role:'menuitem',
      onClick:()=>onNavigate(product.surface),
    },product.label))
  )
);
const module={exports:{}};
new Function('require','module','exports',compiled)(name=>{
  if(name==='./CodeWorkspace')return {default:Workspace};
  if(name==='./ProductSwitcher')return {default:ProductSwitcher};
  return require(name);
},module,module.exports);
function find(tree,predicate){if(!React.isValidElement(tree))return;if(predicate(tree))return tree;for(const child of React.Children.toArray(tree.props.children)){const result=find(child,predicate);if(result)return result;}}
function flatten(children){
  return React.Children.toArray(children).map(child=>{
    if(typeof child==='string'||typeof child==='number')return String(child);
    if(React.isValidElement(child))return flatten(child.props.children);
    return '';
  }).join('');
}

test('dedicated Code shell uses the canonical workspace and six-product switcher',()=>{
  const navigations=[];let searches=0;const guard=()=>{};const openRun=()=>{};
  const tree=module.exports.default({onNavigate:surface=>navigations.push(surface),onSearch:()=>searches++,onRegisterLeaveGuard:guard,onOpenRun:openRun});
  const workspace=find(tree,node=>node.type===Workspace);
  assert.equal(workspace.props.onRegisterLeaveGuard,guard);
  assert.equal(workspace.props.onOpenRun,openRun);
  workspace.props.onOpenChat();
  for(const label of ['Runs & evidence','Connectors','Open Falcon']) {
    const button=find(tree,node=>node.type==='button'&&flatten(node.props.children)===label);
    assert.ok(button,`missing ${label}`);button.props.onClick();
  }
  find(tree,node=>node.type==='button'&&flatten(node.props.children)==='Search Falcon').props.onClick();
  const switcher=find(tree,node=>node.type===ProductSwitcher);
  assert.ok(switcher);assert.equal(switcher.props.currentSurface,'code');
  switcher.props.onNavigate('chat');
  assert.deepEqual(navigations,['chat','runs','connectors','chat','chat']);assert.equal(searches,1);
  const html=renderToStaticMarkup(tree);
  assert.match(html,/Falcon Code product/);assert.match(html,/Canonical workspace fixture/);
  for (const label of FALCON_PRODUCTS.map(item => item.label)) assert.match(html, new RegExp(label));
  assert.match(html,/Language servers and a Monaco editor are not connected yet/);
  assert.doesNotMatch(html,/class="sidebar"/);
  assert.doesNotMatch(html,/product-rail/);
  assert.match(source,/ProductSwitcher/);
});
