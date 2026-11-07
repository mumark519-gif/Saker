import test from 'node:test';
import assert from 'node:assert/strict';
import { createChatProtocol } from '../src/lib/chatProtocol.ts';

const run = { id: 'a'.repeat(32), workflow: 'finance.company_analysis', status: 'queued', primary_symbol: 'NVDA', comparison_symbols: ['AMD'] };
const route = { provider: 'falcon', model: 'falcon-finance' };

test('metadata is consumed correctly at every possible network split', () => {
  const encoded = `__ROUTE__${JSON.stringify(route)}\n__WORKFLOW__${JSON.stringify(run)}\nQueued.\nOpen Finance.`;
  for (let split = 0; split <= encoded.length; split++) {
    let text = '', receivedRun, receivedRoute;
    const consume = createChatProtocol({ text: value => { text += value; }, route: value => { receivedRoute = value; }, workflow: value => { receivedRun = value; } });
    consume(encoded.slice(0, split)); consume(encoded.slice(split)); consume('', true);
    assert.equal(text, 'Queued.\nOpen Finance.');
    assert.deepEqual(receivedRun, run); assert.deepEqual(receivedRoute, route);
  }
});

test('ordinary text, partial prefixes and body markers are preserved', () => {
  for (const input of ['__', 'Hello\n__WORKFLOW__not metadata', '_hello', 'plain text']) {
    let output = '';
    const consume = createChatProtocol({ text: value => { output += value; } });
    for (const character of input) consume(character);
    consume('', true);
    assert.equal(output, input);
  }
});

test('invalid workflow metadata cannot become an actionable run', () => {
  let text = '', called = false;
  const consume = createChatProtocol({ text: value => { text += value; }, workflow: () => { called = true; } });
  consume('__WORKFLOW__{"id":"../../etc","workflow":"finance.company_analysis"}\nSafe text', true);
  assert.equal(called, false); assert.equal(text, 'Safe text');
});

test('oversized metadata is never dispatched, regardless of network chunking', () => {
  const input = `__WORKFLOW__${JSON.stringify({ ...run, primary_symbol: 'A'.repeat(9000) })}\nBody`;
  for (const split of [0, 100, 8193, input.length]) {
    let text = '', called = false;
    const consume = createChatProtocol({ text: value => { text += value; }, workflow: () => { called = true; } });
    consume(input.slice(0, split)); consume(input.slice(split)); consume('', true);
    assert.equal(called, false); assert.equal(text, input);
  }
});
