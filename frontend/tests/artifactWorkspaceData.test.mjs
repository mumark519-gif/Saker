import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

function loader(api) {
  const source = readFileSync(new URL('../src/lib/artifactWorkspaceData.ts', import.meta.url), 'utf8');
  const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
  const module = { exports: {} };
  new Function('require', 'module', 'exports', compiled)(() => api, module, module.exports);
  return module.exports.loadArtifactWorkspace;
}

test('linked research report opens by exact ID even outside the library page', async () => {
  const calls = [];
  const selected = { id: 'research-report', content: 'Cited evidence', current_version: 2 };
  const load = loader({
    listEditableArtifacts: async () => [{ id: 'another-report' }], getArtifacts: async () => [],
    getEditableArtifact: async id => { calls.push(id); return selected; },
    listEditableArtifactVersions: async id => { calls.push(id); return [{ version: 1, content: 'Original evidence' }]; },
  });
  const result = await load('research-report');
  assert.equal(result.selected, selected);
  assert.equal(result.versions[0].version, 1);
  assert.deepEqual(calls, ['research-report', 'research-report']);
});

test('ordinary library load does not invent a selected report', async () => {
  const load = loader({ listEditableArtifacts: async () => [], getArtifacts: async () => [] });
  assert.deepEqual(await load(), { items: [], generated: [], selected: null, versions: [] });
});

test('missing or denied linked report propagates a recoverable load error', async () => {
  const load = loader({
    listEditableArtifacts: async () => [], getArtifacts: async () => [],
    getEditableArtifact: async () => { throw new Error('Report unavailable'); },
    listEditableArtifactVersions: async () => [],
  });
  await assert.rejects(load('denied'), /Report unavailable/);
});
