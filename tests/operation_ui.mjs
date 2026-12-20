import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const classNames=new Set();
let phase;
const button={textContent:'Check',disabled:false,classList:{add(...names){names.forEach(n=>classNames.add(n));},remove(...names){names.forEach(n=>classNames.delete(n));}},setAttribute(k,v){this[k]=v},removeAttribute(k){delete this[k]},after(node){phase=node;}};
const context=vm.createContext({document:{createElement(){return {setAttribute(k,v){this[k]=v},remove(){this.removed=true;}}}},TextDecoder,TextEncoder});
vm.runInContext(fs.readFileSync(new URL('../core/operation_ui.js',import.meta.url),'utf8'),context);
const operation=context.x4BeginOperation(button,'Checking','Working');
assert.equal(button.textContent,'Working');assert.equal(button.disabled,true);assert.ok(classNames.has('busy'));assert.equal(phase.textContent,'Checking');
operation.set('Installing');assert.equal(phase.textContent,'Installing');
operation.finish();assert.equal(button.textContent,'Check');assert.equal(button.disabled,false);assert.equal(classNames.size,0);assert.equal(phase.removed,true);
const stages=[];
function response(chunks){return new Response(new ReadableStream({start(c){for(const x of chunks)c.enqueue(new TextEncoder().encode(x));c.close();}}),{headers:{'Content-Type':'application/x-ndjson'}});}
const result=await context.x4ReadProgress(response(['{"sta','ge":"download"}\n{"stage":"verify"}\n','{"result":{"ok":true}}\n']),s=>stages.push(s));
assert.deepEqual(stages,['download','verify']);assert.equal(result.ok,true);
await assert.rejects(context.x4ReadProgress(response(['{"stage":"download"}\n']),()=>{}),/incomplete_progress/);
console.log('Shared operation UI and streamed stages OK');
