import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';

function compileApi() {
  const source=readFileSync(new URL('../src/lib/api.ts',import.meta.url),'utf8').replaceAll('import.meta','({env:{}})');
  const code=ts.transpileModule(source,{compilerOptions:{target:ts.ScriptTarget.ES2020,module:ts.ModuleKind.CommonJS}}).outputText;
  const module={exports:{}};new Function('require','module','exports',code)(()=>({}),module,module.exports);return module.exports;
}

test('image generation client sends the bounded provider contract',async()=>{
  const requests=[];const oldStorage=globalThis.localStorage,oldFetch=globalThis.fetch;
  globalThis.localStorage={getItem(){return 'fixture-token';}};
  globalThis.fetch=async(url,init)=>{requests.push({url,method:init.method,body:JSON.parse(init.body)});return{ok:true,status:200,json:async()=>({name:'saved.png',status:'complete'})};};
  try {
    const result=await compileApi().generateImageArtifact('A precise falcon illustration','1536x1024','high');
    assert.equal(result.name,'saved.png');
    assert.deepEqual(requests,[{url:'/api/v1/artifacts/image',method:'POST',body:{prompt:'A precise falcon illustration',size:'1536x1024',quality:'high'}}]);
  } finally {globalThis.localStorage=oldStorage;globalThis.fetch=oldFetch;}
});

test('composer exposes only implemented capability destinations',()=>{
  const source=readFileSync(new URL('../src/components/ChatView.tsx',import.meta.url),'utf8');
  for(const label of ['Add files','Web search','Deep research','Create an image'])assert.match(source,new RegExp(`<strong>${label}</strong>`));
  assert.match(source,/onNavigate\("research"\)/);
  assert.match(source,/onNavigate\("artifacts"\)/);
  assert.doesNotMatch(source,/composer-mode-switch/);
  assert.doesNotMatch(source,/<strong>Video generation<\/strong>/);
});

test('Library image workflow waits for provider success before refreshing saved files',()=>{
  const source=readFileSync(new URL('../src/components/ArtifactWorkspace.tsx',import.meta.url),'utf8');
  assert.match(source,/await generateImageArtifact\(prompt,imageSize,imageQuality\); setImagePrompt\(""\); await refresh\(\)/);
  assert.match(source,/Requires a configured image provider/);
});
