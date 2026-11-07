import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
import React from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const require=createRequire(import.meta.url);
const code=ts.transpileModule(readFileSync(new URL('../src/components/WorkRunResult.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const module={exports:{}};
new Function('require','module','exports',code)(require,module,module.exports);
const render=job=>renderToStaticMarkup(React.createElement(module.exports.default,{job}));
test('completed status without Proof never labels a recorded result verified',()=>{
  for(const proof_available of [false,undefined]) {
    const html=render({status:'completed',proof_available,result:{summary:'<script>unsafe</script>'}});
    assert.match(html,/Recorded result — verification unavailable/);
    assert.match(html,/Completion is not verified/);
    assert.doesNotMatch(html,/>Verified result<|<script>/);
    assert.match(html,/&lt;script&gt;/);
  }
});
test('available Proof permits the verified result label only for completed Runs',()=>{
  assert.match(render({status:'completed',proof_available:true,result:{summary:'Observed'}}),/>Verified result</);
  for(const status of ['pending','running','failed','cancelled']) assert.equal(render({status,proof_available:true,result:{}}),'');
});
test('needs-attention API state retains recorded output without asserting verification',()=>{
  for(const proof_available of [false,undefined,true]) {
    const html=render({status:'needs_attention',proof_available,result:{summary:'Preserved output'}});
    assert.match(html,/Preserved output/);
    assert.match(html,/Recorded result — verification unavailable/);
    assert.doesNotMatch(html,/>Verified result</);
  }
});
test('missing recorded output is explicit rather than an empty result panel',()=>{
  for(const result of [null,undefined]) assert.match(render({status:'needs_attention',result}),/No result has been recorded/);
  assert.match(render({status:'needs_attention',result:0}),/<pre>0<\/pre>/);
});
