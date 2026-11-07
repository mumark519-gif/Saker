import test from 'node:test';
import assert from 'node:assert/strict';
import { valuationSnapshot } from '../src/lib/financeValuation.ts';

test('valuation snapshot formats an auditable available market comparison', () => {
  const result = valuationSnapshot({
    price_comparison_status: 'available', currency: 'USD',
    market_price: 50, dcf_value_per_share: 60, comps_value_per_share: 55,
    dcf_upside_downside: 0.2, comps_upside_downside: 0.1,
    market_price_as_of: '2026-09-24', fundamentals_as_of: '2026-07-31',
    fundamentals_status: 'current',
    dcf_evidence_status: 'illustrative', dcf_cash_flow_basis: 'operating_cash_flow_less_capex_proxy',
  });
  assert.equal(result.comparisonAvailable, true);
  assert.equal(result.marketPrice, '50 USD');
  assert.equal(result.dcfUpside, '20%');
  assert.equal(result.compsUpside, '10%');
  assert.equal(result.fundamentalsCurrent, true);
  assert.match(result.dcfBasisNote, /Illustrative DCF.*proxy/);
});

test('valuation snapshot never presents withheld upside as an actionable number', () => {
  const result = valuationSnapshot({
    price_comparison_status: 'unavailable',
    price_comparison_reason: 'Company overview fundamentals are too old.',
    market_price: 50, dcf_value_per_share: 60,
    dcf_upside_downside: 0.2,
    fundamentals_status: 'not_current',
  });
  assert.equal(result.comparisonAvailable, false);
  assert.equal(result.dcfValue, '60');
  assert.equal(result.dcfUpside, '—');
  assert.equal(result.compsUpside, '—');
  assert.equal(result.reason, 'Company overview fundamentals are too old.');
  assert.equal(result.fundamentalsCurrent, false);
  assert.equal(valuationSnapshot(null).marketPrice, '—');
});

test('older DCF values disclose a missing cash-flow basis', () => {
  const result = valuationSnapshot({ dcf_value_per_share: 60, price_comparison_status: 'available' });
  assert.match(result.dcfBasisNote, /older run does not record/);
});

test('provider-versus-SEC cash-flow conflict withholds DCF upside but keeps independent comps', () => {
  const result = valuationSnapshot({
    price_comparison_status: 'available', currency: 'USD', market_price: 50,
    dcf_value_per_share: 60, comps_value_per_share: 55,
    dcf_upside_downside: null, comps_upside_downside: 0.1,
    dcf_source_conflict_reason: 'Review the matching SEC cash-flow filing.',
    dcf_evidence_status: 'illustrative', dcf_cash_flow_basis: 'operating_cash_flow_less_capex_proxy',
  });
  assert.equal(result.dcfUpside, '—');
  assert.equal(result.compsUpside, '10%');
  assert.equal(result.dcfSourceConflictReason, 'Review the matching SEC cash-flow filing.');
});
