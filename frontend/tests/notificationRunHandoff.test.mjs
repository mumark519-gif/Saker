import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

const source = readFileSync(new URL('../src/components/ProductView.tsx', import.meta.url), 'utf8');
const tree = ts.createSourceFile('ProductView.tsx', source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
let handler;
function visit(node) {
  if (ts.isVariableDeclaration(node) && node.name.getText(tree) === 'reviewNotifiedRun') handler = node.initializer.getText(tree);
  ts.forEachChild(node, visit);
}
visit(tree);
assert.ok(handler, 'Test the real notification navigation handler');
const compiled = ts.transpileModule(`const handler = ${handler};`, {compilerOptions:{target:ts.ScriptTarget.ES2022}}).outputText;

test('notification Run handoff is applied only after guarded navigation clears old links', () => {
  const location = {href:'http://localhost/#/notifications'};
  const history = {state:{falconIndex:4}, replaceState(state, _, url){this.state=state;location.href=String(url);}};
  let accepted;
  const onNavigate = (surface, after) => {
    assert.equal(surface, 'runs');
    accepted = () => {location.href='http://localhost/#/runs'; after();};
  };
  const runId = 'a'.repeat(32);
  const callback = new Function('window','onNavigate',`${compiled}\nreturn handler;`)({location,history},onNavigate);
  callback(runId);
  assert.equal(location.href,'http://localhost/#/notifications', 'No handoff before leave guard accepts');
  accepted();
  assert.equal(new URL(location.href).searchParams.get('work_run'),runId);
  assert.equal(new URL(location.href).hash,'#/runs');
  assert.deepEqual(history.state,{falconIndex:4}, 'Preserve navigation history metadata');
});
