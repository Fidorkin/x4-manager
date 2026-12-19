import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const make=(tag,textContent)=>({tag,textContent,style:{},children:[],
  append(...els){this.children.push(...els);this.lastChild=els.at(-1)},
  replaceChildren(...els){this.children=els},setAttribute(){}});
const section=make('div'), calls=[];
const candidate={known_pattern:true,can_repair:true,service:'failed',log:'missing',port_listening:false};
const responses=[candidate,{ok:false},candidate,{ok:true},{service:'active',log:'present',port_listening:true}];
const fetch=async(url,params)=>{
  assert.equal(url,'/api/components');
  const action=params.headers['X-X4-Action'];calls.push(action);
  assert.equal(params.body,action==='rdp-check'?'{}':'{"confirm":true}');
  return {ok:true,json:async()=>responses.shift()};
};
vm.runInNewContext(fs.readFileSync(new URL('../core/modules/system/rdp/client.js',import.meta.url),'utf8'),
  {make,section,card:{},id:'system-rdp',label:ru=>ru,fetch});
const [check,fix]=section.children[0].children;
assert.equal(fix.hidden,true);
await Promise.all([check.onclick(),check.onclick()]);
assert.equal(fix.hidden,false);
assert.equal(fix.textContent,'Исправить');
await fix.onclick();
assert.equal(fix.textContent,'Исправить повторно');
await fix.onclick();
assert.equal(fix.hidden,true);
assert.deepEqual(calls,['rdp-check','rdp-repair','rdp-check','rdp-repair','rdp-check']);
