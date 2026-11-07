import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import ts from 'typescript';
const require=createRequire(import.meta.url);

function render(busy=false) {
  const refs=[],effects=[]; let cancelled=0;
  const hooks={useEffect(effect){effects.push(effect);},useId(){return 'id';},useRef(){const ref={current:{focus(){ref.focused=true;}}};refs.push(ref);return ref;}};
  const code=ts.transpileModule(readFileSync(new URL('../src/components/ConfirmDialog.tsx',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
  const module={exports:{}};
  new Function('require','module','exports',code)(name=>name==='react'?hooks:require(name),module,module.exports);
  const tree=module.exports.default({title:'Confirm',description:'Action',confirmLabel:'Confirm',busy,onConfirm(){},onCancel(){cancelled++;}});
  return {refs,effects,handler:tree.props.children.props.onKeyDown,get cancelled(){return cancelled;}};
}
function event(key,shiftKey=false){return {key,shiftKey,preventDefault(){this.prevented=true;},stopPropagation(){this.stopped=true;}};}

test('Escape stays inside confirmation dialog, including pending requests',()=>{
  for(const busy of [false,true]) {
    const h=render(busy);const e=event('Escape');h.handler(e);
    assert.equal(e.stopped,true);assert.equal(e.prevented,true);assert.equal(h.cancelled,busy?0:1);
  }
});
test('Tab from dialog container enters actions in the requested direction',()=>{
  const prior=globalThis.document;
  try {
    for(const reverse of [false,true]) {
      const h=render();globalThis.document={activeElement:h.refs[2].current};const e=event('Tab',reverse);h.handler(e);
      assert.equal(e.prevented,true);assert.equal(h.refs[reverse?1:0].focused,true);
    }
  } finally {globalThis.document=prior;}
});
test('pending dialog prevents Tab from leaving its disabled actions',()=>{
  const h=render(true);const e=event('Tab');h.handler(e);assert.equal(e.prevented,true);
});

test('modal isolates nested background and restores existing inert state before focus',()=>{
  const priorDocument=globalThis.document,priorElement=globalThis.HTMLElement;
  class Element {
    constructor(inert=false){this.inert=inert;this.children=[];this.parentElement=null;this.isConnected=true;}
    append(child){this.children.push(child);child.parentElement=this;}
    focus(){this.focused=true;}
  }
  try {
    globalThis.HTMLElement=Element;
    const body=new Element(),root=new Element(),screen=new Element(),backdrop=new Element(),dialog=new Element(),outside=new Element(true),trigger=new Element();
    body.append(root);body.append(outside);root.append(screen);root.append(backdrop);backdrop.append(dialog);
    trigger.focus=()=>{assert.equal(screen.inert,false);assert.equal(outside.inert,true);trigger.focused=true;};
    globalThis.document={body,activeElement:trigger};
    const h=render();h.refs[2].current=dialog;const cleanup=h.effects[0]();
    assert.equal(screen.inert,true);assert.equal(outside.inert,true);assert.equal(root.inert,false);assert.equal(backdrop.inert,false);
    cleanup();assert.equal(trigger.focused,true);
    trigger.focused=false;trigger.isConnected=false;const cleanupAgain=h.effects[0]();cleanupAgain();assert.equal(trigger.focused,false);
  } finally {globalThis.document=priorDocument;globalThis.HTMLElement=priorElement;}
});
