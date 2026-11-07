import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createConversationScroll,nearConversationBottom} from '../src/lib/conversationScroll.ts';

function element(){
  return {scrollTop:0,scrollHeight:1000,clientHeight:300,calls:[],scrollTo(options){
    this.calls.push(options);
    this.scrollTop=Math.max(0,this.scrollHeight-this.clientHeight);
  }};
}

test('new conversation and successive stream frames follow without animated drift',()=>{
  const controller=createConversationScroll(),view=element();
  assert.equal(controller.follow(view),true);
  assert.equal(view.scrollTop,700);
  view.scrollHeight=1100;
  assert.equal(controller.follow(view),true);
  assert.equal(view.scrollTop,800);
  assert.ok(view.calls.every(call=>call.behavior==='auto'));
});

test('upward reading pauses even within bottom threshold and new frames preserve position',()=>{
  const controller=createConversationScroll(),view=element();controller.follow(view);
  view.scrollTop=680;
  assert.equal(nearConversationBottom(view),true);
  assert.equal(controller.observe(view),false);
  view.scrollHeight=1600;
  assert.equal(controller.follow(view),false);
  assert.equal(view.scrollTop,680);
  assert.equal(view.calls.length,1);
});

test('scrolling back near bottom restores follow while an intermediate position does not',()=>{
  const controller=createConversationScroll(),view=element();controller.follow(view);
  view.scrollTop=200;controller.observe(view);
  view.scrollTop=400;assert.equal(controller.observe(view),false);
  view.scrollTop=690;assert.equal(controller.observe(view),true);
  view.scrollHeight=1200;controller.follow(view);
  assert.equal(view.scrollTop,900);
});

test('explicit latest action resumes and a new conversation clears old reader intent',()=>{
  const controller=createConversationScroll(),view=element();controller.follow(view);
  view.scrollTop=100;controller.observe(view);
  assert.equal(controller.resume(view),true);
  assert.equal(view.scrollTop,700);
  view.scrollTop=100;controller.observe(view);
  controller.reset();assert.equal(controller.follow(view),true);
});

test('short conversations are at bottom and invalid layout data is not',()=>{
  assert.equal(nearConversationBottom({scrollHeight:200,clientHeight:300,scrollTop:0}),true);
  assert.equal(nearConversationBottom({scrollHeight:NaN,clientHeight:300,scrollTop:0}),false);
});

test('composer resize and browser scroll clamping do not invent upward reader intent',()=>{
  const controller=createConversationScroll(),view=element();controller.follow(view);
  view.clientHeight=400;view.scrollTop=600;
  assert.equal(controller.observe(view),true);
  view.clientHeight=250;
  assert.equal(controller.follow(view),true);
  assert.equal(view.scrollTop,750);
  view.scrollTop=300;controller.observe(view);
  view.clientHeight=400;
  assert.equal(controller.observe(view),false);
  assert.equal(controller.follow(view),false);
});

test('Chat wires reader observation, scoped reset and accessible recovery',()=>{
  const source=readFileSync(new URL('../src/components/ChatView.tsx',import.meta.url),'utf8');
  assert.match(source,/conversationScroll\.current\.observe\(event\.currentTarget\)/);
  assert.match(source,/conversationScroll\.current\.reset\(\)/);
  assert.match(source,/\[chatId, incognito\]/);
  assert.match(source,/aria-label="Jump to latest messages"/);
  assert.match(source,/conversationScroll\.current\.resume\(listRef\.current\)/);
  assert.doesNotMatch(source,/listRef\.current\?\.scrollTo/);
});
