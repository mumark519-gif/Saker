import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
const file=ts.createSourceFile('ChatView.tsx',readFileSync(new URL('../src/components/ChatView.tsx',import.meta.url),'utf8'),ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX);
let declaration;
function visit(n){if(ts.isFunctionDeclaration(n)&&n.name?.text==='editMessage')declaration=n.getText(file);ts.forEachChild(n,visit);}visit(file);assert.ok(declaration);
const code=ts.transpileModule(declaration,{compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText;
function invoke({draft='',active=false,loading=false}={}){
  const result={draft,focused:false};
  new Function('composerActive','loading','draft','setDraft','areaRef',`${code};editMessage('Original prompt');`)(active,loading,draft,v=>result.draft=v,{current:{focus(){result.focused=true;}}});
  return result;
}
test('editing a previous prompt only fills and focuses an empty composer',()=>{
  assert.deepEqual(invoke(),{draft:'Original prompt',focused:true});
});
test('editing cannot overwrite a draft or interrupt active generation/loading',()=>{
  assert.deepEqual(invoke({draft:'Unsaved work'}),{draft:'Unsaved work',focused:false});
  assert.deepEqual(invoke({active:true}),{draft:'',focused:false});
  assert.deepEqual(invoke({loading:true}),{draft:'',focused:false});
});
