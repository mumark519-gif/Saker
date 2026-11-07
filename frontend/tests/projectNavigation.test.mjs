import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';

// Execute the actual JSX navigation handler without mounting unrelated workspaces.
const source=readFileSync(new URL('../src/components/ProductView.tsx',import.meta.url),'utf8');
const file=ts.createSourceFile('ProductView.tsx',source,ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX);
let handler;
function visit(node){
  if(ts.isJsxAttribute(node)&&node.name.getText(file)==='onClick'&&node.initializer&&ts.isJsxExpression(node.initializer)){
    const expression=node.initializer.expression;
    if(expression?.getText(file).includes('onNavigate(item === "Files"'))handler=expression.getText(file);
  }
  ts.forEachChild(node,visit);
}
visit(file);
assert.ok(handler,'Projects navigation handler must exist');
function click(surface,item){
  const navigation=[],tabs=[];
  new Function('surface','item','onNavigate','setTab',`return (${handler})();`)(surface,item,value=>navigation.push(value),value=>tabs.push(value));
  return {navigation,tabs};
}
test('Projects Files and Knowledge open their real routes',()=>{
  assert.deepEqual(click('projects','Files'),{navigation:['files'],tabs:[]});
  assert.deepEqual(click('projects','Knowledge'),{navigation:['knowledge'],tabs:[]});
});
test('Projects Overview and agent tabs remain local selections',()=>{
  assert.deepEqual(click('projects','Overview'),{navigation:[],tabs:['Overview']});
  assert.deepEqual(click('agents','Builder'),{navigation:[],tabs:['Builder']});
});
