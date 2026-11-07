import test from 'node:test';
import assert from 'node:assert/strict';
import { financeMarketError, financeMarketPath, recentMarketPoints } from '../src/lib/financeMarket.ts';

test('market lookup routes all five asset classes to their authenticated Finance endpoints', () => {
  assert.equal(financeMarketPath('stock', ' nvda '), '/finance/market/quote?symbol=NVDA&asset_type=stock');
  assert.equal(financeMarketPath('etf', ' spy '), '/finance/market/quote?symbol=SPY&asset_type=etf');
  assert.equal(financeMarketPath('crypto', ' btc ', ' usd '), '/finance/market/crypto?symbol=BTC&quote=USD');
  assert.equal(financeMarketPath('fx', ' eur ', ' usd '), '/finance/market/fx?base=EUR&quote=USD');
  assert.equal(financeMarketPath('commodity', 'gold'), '/finance/market/commodities/GOLD?interval=monthly&limit=24');
});

test('market lookup rejects malformed symbols before a provider request', () => {
  assert.throws(() => financeMarketPath('stock', '../secrets'), /valid stock or ETF ticker/);
  assert.throws(() => financeMarketPath('fx', 'EUR', 'US'), /three-letter currency/);
  assert.throws(() => financeMarketPath('crypto', 'B', 'USD'), /2–12 character/);
  assert.throws(() => financeMarketPath('commodity', 'unknown'), /supported commodity/);
});

test('commodity observations show the newest valid dated point first', () => {
  const points = recentMarketPoints([
    { date: '2026-01-01', value: 10 }, { date: '2026-03-01', value: 30 },
    { date: '2026-02-01', value: 20 }, { date: '2026-04-01', value: 'missing' },
  ], 2);
  assert.deepEqual(points.map((point) => point.value), [30, 20]);
  assert.deepEqual(recentMarketPoints(null), []);
});

test('market quota errors show a bounded retry time rather than a generic failure', () => {
  const daily = Object.assign(new Error('Provider quota reached.'), { status: 429, retryAfterSeconds: 86_400 });
  assert.match(financeMarketError(daily), /24 hours/);
  const short = Object.assign(new Error('Provider quota reached.'), { status: 429, retryAfterSeconds: 300 });
  assert.match(financeMarketError(short), /5 minutes/);
  assert.equal(financeMarketError(new Error('No quote.')), 'No quote.');
});
