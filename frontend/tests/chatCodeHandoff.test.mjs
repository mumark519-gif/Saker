import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

test('automatic coding Work exposes both Falcon Code and evidence review',()=>{
  const source=readFileSync(new URL('../src/components/ChatView.tsx',import.meta.url),'utf8');
  assert.match(source,/createdWork\.kind==="coding_v1"/);
  assert.match(source,/onNavigate\("code"\)/);
  assert.match(source,/Open Falcon Code/);
  assert.match(source,/onWorkRun\(createdWork\.id\)/);
  assert.match(source,/Review run/);
});
