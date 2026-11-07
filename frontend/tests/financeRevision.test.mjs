import test from 'node:test';
import assert from 'node:assert/strict';
import { financeRevisionDraft } from '../src/lib/financeRevision.ts';

test('revision copies explicit monetary overrides without freezing sourced company inputs', () => {
  const draft = financeRevisionDraft({
    primary_symbol: 'NVDA', comparison_symbols: ['AMD'], goal: 'Compare the two',
    assumptions: {
      discount_rate: 0.12, terminal_growth_rate: 0.03, forecast_growth_rates: [0.08, 0.07],
      base_free_cash_flow: 300, base_free_cash_flow_source: 'Annual operating cash flow less capital expenditures',
      net_debt: -200, net_debt_source: 'User supplied in valuation currency (USD)',
      shares_outstanding: 100, shares_outstanding_source: 'Company overview source',
    },
  });
  assert.equal(draft.primarySymbol, 'NVDA');
  assert.equal(draft.discountRate, '12');
  assert.equal(draft.forecastGrowthRates, '8, 7');
  assert.equal(draft.baseFreeCashFlow, '');
  assert.equal(draft.netDebt, '-200');
  assert.equal(draft.sharesOutstanding, '');
});

test('revision preserves analyst FCFF components without converting them into a raw override', () => {
  const draft = financeRevisionDraft({
    primary_symbol: 'NVDA', comparison_symbols: ['AMD'], goal: 'Review FCFF',
    assumptions: {
      discount_rate: 0.1, terminal_growth_rate: 0.03, forecast_growth_rates: [0.05],
      base_free_cash_flow: 640, base_free_cash_flow_source: 'Analyst-supplied components',
      fcff_calculation: {
        inputs: { ebit: 1000, tax_rate: 0.25, depreciation_and_amortization: 120,
          capital_expenditures: 200, change_in_net_working_capital: 30 },
        currency: 'USD', period_end: '2026-01-31', source_reference: 'FY filing adjustment worksheet',
      },
    },
  });
  assert.equal(draft.baseFreeCashFlow, '');
  assert.equal(draft.fcffComponents?.ebit, '1000');
  assert.equal(draft.fcffComponents?.taxRate, '25');
  assert.equal(draft.fcffComponents?.source, 'FY filing adjustment worksheet');
});
