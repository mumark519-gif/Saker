import test from 'node:test';
import assert from 'node:assert/strict';
import { formatPercentagePointDifference, resolveFinanceRisks } from '../src/lib/financeEvidence.ts';

test('risk evidence resolves source IDs and keeps model calculations separate', () => {
  const sources = [
    { citation_id: 'nvda-overview', title: 'NVIDIA overview' },
    { citation_id: 'amd-overview', title: 'AMD overview' },
  ];
  const risks = resolveFinanceRisks([
    { title: 'Elevated market sensitivity', evidence: 'Beta 1.8', severity: 'high', citation_ids: ['nvda-overview', 'nvda-overview', 'missing'], calculation_refs: ['analysis.dcf'] },
  ], sources);
  assert.equal(risks[0].sources.length, 1);
  assert.equal(risks[0].sources[0].sourceIndex, 0);
  assert.equal(risks[0].sources[0].source.title, 'NVIDIA overview');
  assert.deepEqual(risks[0].missingCitationIds, ['missing']);
  assert.deepEqual(risks[0].calculationRefs, ['analysis.dcf']);
});

test('malformed risk payloads do not create fictitious evidence links', () => {
  assert.deepEqual(resolveFinanceRisks(null, []), []);
  const risks = resolveFinanceRisks([null, { citation_ids: 'bad', calculation_refs: [3, 'assumptions'] }], []);
  assert.equal(risks.length, 1);
  assert.deepEqual(risks[0].sources, []);
  assert.deepEqual(risks[0].calculationRefs, ['assumptions']);
});

test('operating-rate differences are labeled as percentage points', () => {
  assert.equal(formatPercentagePointDifference(5), '+5.0 pp');
  assert.equal(formatPercentagePointDifference(-2.5), '-2.5 pp');
  assert.equal(formatPercentagePointDifference(null), '—');
});
