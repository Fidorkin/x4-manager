import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
const nodes=new Map();
const timers=[];
const badge={dataset:{},setAttribute(){},textContent:""};
const title={after(node){assert.equal(node,badge)}};
const document={
  documentElement:{lang:"ru"},hidden:false,
  createElement:()=>badge,querySelector:()=>title,
  getElementById(id){if(!nodes.has(id))nodes.set(id,{});return nodes.get(id)},
  addEventListener(){}
};
let printState="idle",fail=false;
const fetch=async path=>{
  if(fail&&path==="/api/print-state")throw Error("offline");
  return {ok:true,json:async()=>path==="/api/print-state"?{state:printState}:
    {klipper:{serial:"/dev/ttyS0",state:"ready"},fluidd:{address:"http://192.168.31.11/",state:"ready"}}}
};
let lang;
runInNewContext(readFileSync("core/printer_status/client.js","utf8"),{
  document,fetch,AbortController,setTimeout,clearTimeout,setInterval:fn=>timers.push(fn),
  MutationObserver:class{constructor(fn){lang=fn}observe(){}}
});
const tick=()=>new Promise(resolve=>setImmediate(resolve));
await tick();
assert.equal(badge.textContent,"Простой");
assert.equal(nodes.get("demo-klipper-port").textContent,"/dev/ttyS0");
assert.equal(nodes.get("demo-fluidd-address").textContent,"http://192.168.31.11/");
for(const [state,text] of [["printing","Печатает"],["paused","Пауза"],["busy","Неизвестно"],["unknown","Неизвестно"]]){
  printState=state;timers[0]();await tick();assert.equal(badge.textContent,text);
}
document.documentElement.lang="en";lang();assert.equal(badge.textContent,"Unknown");
printState="printing";timers[0]();await tick();assert.equal(badge.dataset.state,"printing");
fail=true;timers[0]();await tick();assert.equal(badge.dataset.state,"unknown");
console.log("Print badge, language, failure, serial and Fluidd observations OK");
