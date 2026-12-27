import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
const base=new URL("../core/modules/Settings/update_recovery/",import.meta.url);
const locales=Object.fromEntries(["ru","en"].map(k=>[k,JSON.parse(fs.readFileSync(new URL("languages/"+k+".json",base),"utf8"))]));
const code=fs.readFileSync(new URL("init.js",base),"utf8").replace("/*component-locales*/",JSON.stringify(locales));
function el(dataset={}){return {dataset,children:[],textContent:"",append(...v){this.children.push(...v)},replaceChildren(...v){this.children=v},addEventListener(){},setAttribute(k,v){this[k]=v},querySelectorAll(){return []}}}
async function fixture(online,printer="idle"){
 const nodes={},actions=["verify","update","repair","recover"].map(k=>el({updateAction:k}));
 const values=["lastCheck","installed","available","lastVerify"].map(k=>el({value:k}));
 const labels=["lastCheck","installed","available","lastVerify","components","logs"].map(k=>el({label:k}));
 const find=k=>nodes[k]??=el();
 const tabs=["update","modules","trash","backups","settings"].map(k=>el({updateTab:k}));
 const panels=tabs.map(t=>el({updateTabPanel:t.dataset.updateTab}));
 const card={querySelector:find};
 const body={closest:()=>card,querySelector:find,querySelectorAll:s=>s==="[data-update-action]"?actions:s==="[data-label]"?labels:s==="[data-value]"?values:s==="[data-update-tab]"?tabs:s==="[data-update-tab-panel]"?panels:[]};
 const calls=[],timers=[];let starts=0,ends=0,confirms=0;
 let response={server_online:online,can_check:online,can_verify:true,can_apply:online&&printer==="idle",can_recover:false,
  busy:false,helper_available:true,printer_state:printer,installed_release:"0.47.0-dev",release:"0.48.0-dev",
  components:[{id:"x4.core",installed:"0.23.0-dev",available:"0.24.0-dev",state:"update"}]};
 const ctx=vm.createContext({document:{querySelector:()=>body,createElement:()=>el(),documentElement:{lang:"ru"},addEventListener(){},setAttribute(k,v){this[k]=v},querySelectorAll(){return []}},
  MutationObserver:class{observe(){}},window:{confirm(){confirms++;return true}},
  setTimeout:f=>(timers.push(f),timers.length),clearTimeout(){},
  x4StartProgress:()=>{starts++;return {step(){},finish(){ends++}}},
  fetch:async(path,options)=>{calls.push([path,options]);return {ok:true,json:async()=>path.endsWith("status")?response:{accepted:true}}}
 });
 vm.runInContext(code,ctx);
 await new Promise(resolve=>setImmediate(resolve));
 return {calls,nodes,actions,values,labels,tabs,panels,timers,get starts(){return starts},get ends(){return ends},get confirms(){return confirms},setResponse(v){response=v}};
}
const offline=await fixture(false);
assert.equal(offline.tabs[0]["aria-selected"],"true");
offline.tabs[1].onclick();
assert.equal(offline.tabs[1]["aria-selected"],"true");
assert.equal(offline.panels[0].hidden,true);
assert.equal(offline.panels[1].hidden,false);
assert.equal(offline.calls.length,1);
assert.ok(offline.nodes["[data-update-check]"].disabled);
assert.ok(!offline.actions[0].disabled);
assert.equal(offline.labels[0].textContent,"Последняя проверка");
await offline.actions[0].onclick();
assert.equal(offline.calls.at(-1)[1].headers["X-X4-Action"],"verify");
assert.equal(offline.confirms,0);
const printing=await fixture(true,"printing");
assert.equal(printing.calls.filter(x=>x[0].endsWith("action")).length,1);
assert.equal(printing.calls[1][1].headers["X-X4-Action"],"check");
assert.ok(printing.actions[1].disabled);
assert.equal(printing.starts,0);
const active=await fixture(true);
// After the automatically accepted check returns to idle, the foreground update can run.
await active.timers.at(-1)();
await new Promise(resolve=>setImmediate(resolve));
assert.ok(!active.actions[1].disabled);
await active.actions[1].onclick();
assert.equal(active.calls.at(-1)[1].headers["X-X4-Action"],"update");
assert.equal(JSON.parse(active.calls.at(-1)[1].body).confirm,true);
assert.equal(active.confirms,1);
assert.equal(active.starts,1);
console.log("Update recovery UI: auto check, OFFLINE, print guard and confirmation OK");
