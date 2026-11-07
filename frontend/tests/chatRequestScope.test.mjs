import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import ts from 'typescript';
import {recoverPartialResponse} from '../src/lib/chatRecovery.ts';
const file=ts.createSourceFile('ChatView.tsx',readFileSync(new URL('../src/components/ChatView.tsx',import.meta.url),'utf8'),ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX);
let declaration;
function visit(n){if(ts.isVariableDeclaration(n)&&n.name.getText(file)==='send')declaration=n.getText(file);ts.forEachChild(n,visit);}visit(file);assert.ok(declaration);
const code=ts.transpileModule(`const ${declaration};`,{compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText;
function harness(){
  const state={messages:[],draft:'question'},writes=[];let resolve,reject,callbacks;
  const env={
    sendPending:{current:false},workSubmissionGeneration:{current:0},streaming:false,workSubmitting:false,uploading:false,loading:false,contextReady:true,contextBusy:false,
    workMode:false,webForced:false,incognito:false,attachments:[],chatId:1,newlyCreatedChat:{current:null},abortRef:{current:null},selectedProvider:'falcon',
    effectiveFinanceSymbol:null,effectiveNewsStoryId:null,selectedActions:[],recoverPartialResponse,console,
    inferComposerPlan:()=>({web:false,cowork:false,actions:[],note:''}),
    automaticallyRouteConversationWork:async()=>({route:'chat',job:null,reason:'not_work'}),
    onNavigate:()=>{},onChatCreated:()=>{},createChat:async()=>({chat_id:9}),
    uploadDocumentFile:async()=>({id:1}),attachDocumentToChat:async()=>{},
    ApiError:class extends Error{},
  };
  for(const field of ['Error','Messages','Draft','Streaming','StreamText','StreamWorkflow','StreamSources','Route','SelectedActions','Uploading','Attachments','WorkSubmitting','CreatedWork','WorkMode','WebForced']){
    const key=field[0].toLowerCase()+field.slice(1);env[`set${field}`]=value=>{writes.push(key);state[key]=typeof value==='function'?value(state[key]):value;};
  }
  env.streamChat=(...args)=>{callbacks=args;return new Promise((a,b)=>{resolve=a;reject=b;});};
  const send=new Function(...Object.keys(env),`${code};return send;`)(...Object.values(env));
  return{state,writes,env,send,get callbacks(){return callbacks;},finish(value){resolve(value);},fail(error){reject(error);},navigate(){env.workSubmissionGeneration.current++;env.sendPending.current=true;env.abortRef.current=new AbortController();writes.length=0;}};
}
test('late chunks, routing, sources and completion cannot write into another conversation',async()=>{
  const h=harness(),pending=h.send('question');h.navigate();const nextController=h.env.abortRef.current;
  h.callbacks[2]('late text');h.callbacks[3]({provider:'old',model:'old'});h.callbacks[5].onSources([]);h.callbacks[5].onWorkflow({id:'old'});
  h.finish('old final answer');await pending;
  assert.deepEqual(h.writes,[]);assert.equal(h.env.sendPending.current,true);assert.equal(h.env.abortRef.current,nextController);
});
test('late failure cannot replace the new conversation draft or error state',async()=>{
  const h=harness(),pending=h.send('question');h.navigate();h.state.draft='New conversation draft';h.fail(Error('old failure'));await pending;
  assert.deepEqual(h.writes,[]);assert.equal(h.state.draft,'New conversation draft');
});
test('current request still completes and releases its own pending state',async()=>{
  const h=harness(),pending=h.send('question');h.callbacks[2]('answer');h.finish('answer');await pending;
  assert.equal(h.state.messages.length,2);assert.equal(h.state.messages[1].message,'answer');assert.equal(h.env.sendPending.current,false);assert.equal(h.state.streaming,false);
});
test('current interrupted request preserves observed text and a retry draft',async()=>{
  const h=harness(),pending=h.send('question');h.callbacks[2]('partial');h.fail(Error('offline'));await pending;
  assert.equal(h.state.messages[1].message,'partial');assert.equal(h.state.messages[1].response_state,'interrupted');assert.equal(h.state.draft,'question');assert.equal(h.env.sendPending.current,false);
});
