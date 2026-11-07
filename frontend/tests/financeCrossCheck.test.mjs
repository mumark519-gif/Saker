import test from 'node:test';
import assert from 'node:assert/strict';
import { statementCrossChecks, crossCheckAmount, crossCheckDifference, crossCheckSignedAmount } from '../src/lib/financeCrossCheck.ts';

test('statement differences rank material observations first and preserve source IDs', () => {
  const rows = statementCrossChecks([
    { statement_type: 'income_statement', period_type: 'annual', period_end: '2025-12-31',
      metric: 'total_revenue', currency: 'USD', provider: 'alpha_vantage', provider_value: 1200,
      provider_source_ids: ['av-123'], sec_value: 1200, sec_accession: '0001',
      sec_source_id: 'sec-facts-123', sec_filing_url: 'https://www.sec.gov/Archives/edgar/data/1/0001/',
      difference: 0, difference_percent: 0, status: 'within_5_pct_screen' },
    { statement_type: 'income_statement', period_type: 'annual', period_end: '2025-12-31',
      metric: 'net_income', currency: 'USD', provider: 'alpha_vantage', provider_value: 300,
      provider_source_ids: ['av-123'], sec_value: 250, sec_accession: '0001',
      sec_source_id: 'sec-facts-123', sec_filing_url: 'https://www.sec.gov/Archives/edgar/data/1/0001/',
      difference: 50, difference_percent: 0.2, status: 'difference_over_5_pct' },
  ]);
  assert.equal(rows[0].metric, 'net_income');
  assert.deepEqual(rows[0].provider_source_ids, ['av-123']);
  assert.equal(crossCheckAmount(rows[0].provider_value, rows[0].currency), '300 USD');
  assert.equal(crossCheckDifference(rows[0]), '20.0%');
  assert.equal(crossCheckSignedAmount(rows[0]), '+50 USD');
});

test('cross-check links reject non-SEC destinations and malformed values', () => {
  const base = { statement_type: 'cash_flow', period_type: 'annual', period_end: '2025-12-31',
    metric: 'operating_cashflow', currency: 'USD', provider: 'test', provider_value: 100,
    provider_source_ids: [], sec_value: 0, sec_accession: '0001', sec_source_id: 'sec-facts-123',
    difference: 100, difference_percent: null, status: 'difference_over_5_pct' };
  const rows = statementCrossChecks([{ ...base, sec_filing_url: 'javascript:alert(1)' },
    { ...base, provider_value: Number.NaN }]);
  assert.equal(rows.length, 1);
  assert.equal(rows[0].sec_filing_url, null);
  assert.equal(crossCheckDifference(rows[0]), 'SEC baseline is zero');
});
