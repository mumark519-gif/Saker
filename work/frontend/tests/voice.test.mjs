import test from 'node:test';
import assert from 'node:assert/strict';
import { spoken } from '../src/work/voice.ts';

test('voice mode reads answers like a person would, without markdown, code or raw links', () => {
  const answer = '## Plan\n**Pick Alpha** — see [the pricing page](https://alpha.example/pricing).\n```js\nconsole.log(1)\n```\nMore at https://beta.example';
  const said = spoken(answer);
  assert.equal(said, 'Plan Pick Alpha — see the pricing page. I put the code on screen. More at a link');
  assert.equal(spoken('x'.repeat(5000)).length, 4000);
});
