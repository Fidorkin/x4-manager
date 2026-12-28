import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
const source=readFileSync(process.argv[2],"utf8");
const section=(start,end)=>{
  const a=source.indexOf(start),b=source.indexOf(end,a);
  assert.ok(a>=0&&b>a,`Missing test anchors: ${start}, ${end}`);
  return source.slice(a,b);
};
const first=section("  let state, busy=false, serverMode=","  // Render local cards immediately;");
const second=section("  async function sync(id,foreground=true){",'  document.querySelectorAll("[data-language]")');
const gets=[], posts=[];
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject}};
const element=()=>({dataset:{},style:{},setAttribute(key,value){this[key]=value},removeAttribute(key){delete this[key]},replaceChildren(){},append(){}});
const messages=[];
let tasks=0;
const ctx={x4StartProgress:()=>{tasks++;let active=true;return {step(){},finish(){assert.equal(active,true);active=false;tasks--}}},make:element,label:(ru,en)=>en,notify:msg=>messages.push(msg),cards:new Map(),controls:element(),
  document:{getElementById:()=>null,dispatchEvent(){}},CustomEvent:class{},paint(){},location:{reload(){throw Error("unexpected reload")}},
  fetch:()=>{const d=deferred();gets.push(d);return d.promise},
  post:(action,body)=>{assert.equal(action,"server-mode");const d=deferred();posts.push({...d,enabled:body.enabled});return d.promise}};
runInNewContext(first+second+"\nthis.button=modeButton;this.refresh=sync;",ctx);
const button=ctx.button;
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const answer=(i,enabled,online=enabled)=>gets[i].resolve({ok:true,json:async()=>({server_enabled:enabled,online,items:{},issues:[],catalog:{}})});
assert.equal(button.disabled,true);
assert.equal(button.className,"connection-state server-mode-switch");
assert.equal(button.dataset.mode,"unknown");
assert.equal(button["aria-busy"],"true");
const firstGet=ctx.refresh();
answer(0,true,false); await firstGet;
assert.equal(button.textContent,"ONLINE");
assert.equal(button.dataset.mode,"online");
assert.equal(button["aria-checked"],"true");
assert.equal(button.disabled,false);
// A periodic request starts before the toggle is pressed.
const stale=ctx.refresh();
const off=button.onclick();
assert.equal(posts[0].enabled,false);
assert.equal(button.dataset.pending,"true");
assert.equal(button.textContent,"");
assert.equal(button.disabled,true);
await button.onclick();assert.equal(posts.length,1);
posts[0].resolve({server_enabled:false});await off;
assert.equal(button.textContent,"OFFLINE");
assert.equal(button.dataset.mode,"offline");
assert.equal(button["aria-checked"],"false");
assert.equal(button.disabled,false);
answer(1,true);await stale;await tick();
assert.equal(button.textContent,"OFFLINE");
assert.equal(gets.length,3);
answer(2,false);await tick();
// Turn online again even when the update server is unreachable.
const on=button.onclick();assert.equal(posts[1].enabled,true);
posts[1].resolve({server_enabled:true});await on;
assert.equal(button.textContent,"ONLINE");
answer(3,true,false);await tick();
assert.equal(button.textContent,"ONLINE");
// Lost POST response: refresh actual server state before accepting another click.
const fail=button.onclick();posts[2].reject(Error("network"));await fail;
assert.equal(button.disabled,true);
assert.equal(button.textContent,"ONLINE");
assert.equal(button.dataset.mode,"online");
assert.equal(button["aria-checked"],"true");
assert.equal(button.dataset.pending,"false");
answer(4,false);await tick();
assert.equal(button.textContent,"OFFLINE");
assert.equal(button.disabled,false);
assert.ok(messages.some(x=>x.includes("Could not change")));
assert.equal(tasks,0,"All foreground progress tasks finished");
