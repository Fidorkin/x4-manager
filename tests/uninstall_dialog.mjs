import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source=fs.readFileSync(new URL('../core/uninstall_dialog.js',import.meta.url),'utf8');
class Element {
  constructor(tag,text){this.tag=tag;this.textContent=text;this.children=[];this.events={};}
  append(...els){this.children.push(...els);}
  setAttribute(name,value){this[name]=value;}
  addEventListener(name,fn){this.events[name]=fn;}
  showModal(){this.open=true;}
  close(){this.open=false;this.events.close?.();}
  remove(){this.removed=true;}
  focus(){this.focused=true;}
}
function setup(responses, success=true, hanging=false){
  const remove=new Element('button','');remove.title='Удалить X4 Manager';
  const page=new Element('body',''),requests=[],probes=[],timers=[];
  let reloads=0;
  vm.runInNewContext(source,{remove,make:(tag,text)=>new Element(tag,text),label:ru=>ru,
    document:{body:page},post:async(action,body)=>{requests.push([action,body.mask]);return {ok:success,output:'error'}},
    maintenanceError:()=> 'Не выполнено',
    setTimeout:(fn,ms)=>{if(ms!==3000)queueMicrotask(fn);return timers.push(ms)},
    clearTimeout:()=>{},AbortController,fetch:async(url)=>{probes.push(url);if(hanging||responses.shift()===true)return {ok:true};throw Error('offline')},
    location:{reload(){reloads++;}}});
  remove.onclick();
  const dialog=page.children[0],head=dialog.children[0],body=dialog.children[1],options=body.children[0],
    feedback=body.children[1],actions=body.children[2],confirm=actions.children[0],cancel=actions.children[2];
  return {dialog,head,body,options,feedback,confirm,cancel,requests,probes,reloads:()=>reloads,remove};
}
let test=setup([true,false,false]);
assert.equal(test.body.children[2].children[1].className,'x4-operation-stage');
assert.equal(test.dialog.className,'version-dialog uninstall-dialog');
assert.equal(test.head.className,'version-dialog-head');
assert.equal(test.body.className,'version-dialog-body');
assert.equal(test.head.children[1].className,'icon-button');
const rows=test.options.children.slice(1);
assert.ok(rows.every(row=>row.children[0].checked));
for(const row of rows)row.children[0].checked=false;
test.options.onchange();
assert.equal(test.confirm.disabled,true);
await test.confirm.onclick();
assert.equal(test.requests.length,0);
for(const row of rows)row.children[0].checked=true;
test.options.onchange();
const pending=test.confirm.onclick();
assert.equal(test.cancel.disabled,true);
await test.confirm.onclick();
await pending;
assert.deepEqual(test.requests,[['uninstall',7]]);
assert.equal(test.probes.length,3);
assert.equal(test.reloads(),1);
assert.equal(test.confirm.disabled,true);
test.cancel.onclick();assert.equal(test.remove.focused,true);
test=setup([]);
test.options.children[1].children[0].checked=false; // only caches and backups
await test.confirm.onclick();
assert.deepEqual(test.requests,[['uninstall',6]]);
assert.equal(test.reloads(),0);
assert.equal(test.probes.length,0);
test=setup([],false);
await test.confirm.onclick();
assert.equal(test.confirm.disabled,false);
assert.equal(test.options.disabled,false);
assert.equal(test.feedback.textContent,'Не выполнено');
assert.equal(test.reloads(),0);
test=setup([],true,true);
await test.confirm.onclick();
assert.equal(test.reloads(),0);
assert.equal(test.probes.length,15);
assert.match(test.feedback.textContent,/Проверьте состояние/);
console.log('Shared uninstall dialog, selection, failure and full-removal reload OK');
