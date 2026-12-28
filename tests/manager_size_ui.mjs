import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
const label={},value={},footer={querySelector:q=>q.includes("label")?label:value};
const document={hidden:false,documentElement:{lang:"ru"},querySelector:()=>footer,addEventListener(){}};
let bytes=12500000,fail=false,refresh,language,count=0;
const fetch=async path=>{
  assert.equal(path,"/api/manager-size");count++;
  if(fail)throw Error("unavailable");
  return {ok:true,json:async()=>({bytes})};
};
runInNewContext(readFileSync("core/manager_size/client.js","utf8"),{
  document,fetch,AbortController,setTimeout,clearTimeout,
  setInterval:(fn,delay)=>{assert.equal(delay,60000);refresh=fn},
  MutationObserver:class{constructor(fn){language=fn}observe(){}}
});
const tick=()=>new Promise(resolve=>setImmediate(resolve));
await tick();
assert.equal(label.textContent,"Размер Manager");
assert.equal(value.textContent,"12,5 МБ");
document.documentElement.lang="en";language();
assert.equal(value.textContent,"12.5 MB");
bytes=3500000000;await refresh();
assert.equal(value.textContent,"3.5 GB");
document.hidden=true;await refresh();assert.equal(count,2);
document.hidden=false;fail=true;await refresh();
assert.equal(value.textContent,"—");
fail=false;bytes=0;await refresh();assert.equal(value.textContent,"0 B");
bytes=null;await refresh();assert.equal(value.textContent,"—");
