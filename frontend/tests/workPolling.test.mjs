import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
const source = readFileSync(new URL('../src/lib/workPolling.ts', import.meta.url), 'utf8');
const compiled = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText;
const module = {exports:{}};
new Function('module','exports',compiled)(module,module.exports);
const {refreshWorkState,startWorkPolling} = module.exports;
const settle = () => new Promise(resolve => setImmediate(resolve));
function fakeClock() {
  const pending = new Map(); let next = 0;
  return {pending, schedule(callback,delay) { assert.equal(delay,2000); pending.set(++next,callback); return next; }, cancel(id) {pending.delete(id);}, tick() {const [id,callback] = pending.entries().next().value; pending.delete(id); callback();}};
}

test('Mission snapshot refresh applies only a live selection and suppresses stale success and error', async () => {
  const values=[],errors=[];let finish, reject;
  const stop=refreshWorkState(()=>new Promise(resolve=>{finish=resolve;}),value=>values.push(value),error=>errors.push(error));
  stop();finish('old Mission snapshot');await settle();
  assert.deepEqual(values,[]);
  const stopError=refreshWorkState(()=>new Promise((resolve,fail)=>{reject=fail;}),value=>values.push(value),error=>errors.push(error));
  stopError();reject(Error('Old selection error'));await settle();
  assert.deepEqual(errors,[]);
  refreshWorkState(async()=>['current Mission'],value=>values.push(value),error=>errors.push(error));await settle();
  assert.deepEqual(values,[['current Mission']]);
  refreshWorkState(async()=>{throw Error('Current failure');},value=>values.push(value),error=>errors.push(error.message));await settle();
  assert.deepEqual(errors,['Current failure']);
});
test('slow Work requests cannot overlap and retry is scheduled only after settlement', async () => {
  const clock = fakeClock(); let finish, calls = 0; const results = [];
  const stop = startWorkPolling(() => {calls++; return new Promise(resolve => {finish=resolve;});}, value => results.push(value), assert.fail, clock);
  clock.tick(); assert.equal(calls,1); assert.equal(clock.pending.size,0);
  finish('observed'); await settle(); assert.deepEqual(results,['observed']); assert.equal(clock.pending.size,1);
  clock.tick(); assert.equal(calls,2); stop(); finish('stale'); await settle();
  assert.deepEqual(results,['observed']); assert.equal(clock.pending.size,0);
});
test('cleanup cancels idle timers and suppresses in-flight errors', async () => {
  const clock = fakeClock(); const errors = []; let reject;
  const idleStop = startWorkPolling(() => assert.fail('cancelled timer executed'), assert.fail, assert.fail, clock);
  idleStop(); assert.equal(clock.pending.size,0);
  const stop = startWorkPolling(() => new Promise((resolve,fail) => {reject=fail;}), assert.fail, cause => errors.push(cause), clock);
  clock.tick(); stop(); reject(new Error('old selection')); await settle();
  assert.deepEqual(errors,[]); assert.equal(clock.pending.size,0);
});
test('current errors stay visible and polling can recover without overlapping', async () => {
  const clock = fakeClock(); const errors = [], values = []; let calls = 0;
  const stop = startWorkPolling(async () => {if (++calls === 1) throw new Error('offline'); return 'recovered';}, value => values.push(value), cause => errors.push(cause.message), clock);
  clock.tick(); await settle(); assert.deepEqual(errors,['offline']); assert.equal(clock.pending.size,1);
  clock.tick(); await settle(); assert.deepEqual(values,['recovered']); stop(); assert.equal(clock.pending.size,0);
});

test('Work activity refresh waits for both persisted lists and recovers from a failed list', async () => {
  const pending = new Map(); let handle = 0;
  const clock = {
    schedule(callback, delay) { assert.equal(delay, 10000); pending.set(++handle, callback); return handle; },
    cancel(id) { pending.delete(id); },
    tick() { const [id, callback] = pending.entries().next().value; pending.delete(id); callback(); },
  };
  let finishJobs, finishMissions, calls = 0;
  const values = [], errors = [];
  const stop = startWorkPolling(async () => {
    calls++;
    if (calls === 2) throw Error('Mission list unavailable');
    const [jobs, missions] = await Promise.all([
      new Promise(resolve => { finishJobs = resolve; }),
      new Promise(resolve => { finishMissions = resolve; }),
    ]);
    return { jobs, missions };
  }, value => values.push(value), cause => errors.push(cause.message), clock, 10000);
  clock.tick();
  finishJobs([{id:'scheduled-run'}]); await settle();
  assert.equal(pending.size, 0); assert.deepEqual(values, []);
  finishMissions([{id:'remote-mission'}]); await settle();
  assert.deepEqual(values, [{jobs:[{id:'scheduled-run'}],missions:[{id:'remote-mission'}]}]);
  clock.tick(); await settle();
  assert.deepEqual(errors, ['Mission list unavailable']); assert.equal(pending.size, 1);
  clock.tick(); stop();
  finishJobs([{id:'stale-run'}]); finishMissions([]); await settle();
  assert.equal(values.length, 1); assert.equal(pending.size, 0);
});
