import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
const base=new URL("../core/modules/Settings/update_recovery/",import.meta.url);
const locales=Object.fromEntries(["ru","en"].map(k=>[k,JSON.parse(fs.readFileSync(new URL("languages/"+k+".json",base),"utf8"))]));
const code=fs.readFileSync(new URL("init.js",base),"utf8").replace("/*component-locales*/",JSON.stringify(locales));
function el(tag="div",dataset={}){return {tag,dataset,children:[],style:{},listeners:{},textContent:"",classList:{toggle(){}},append(...v){this.children.push(...v)},replaceChildren(...v){this.children=v},addEventListener(k,f){this.listeners[k]=f},remove(){},close(v){this.returnValue=v;this.listeners.close?.()},setAttribute(k,v){this[k]=v},querySelectorAll(){return []},focus(){},showModal(){this.open=true}}}
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const mainId="x4.extension.emmc",moduleId="x4.module.equipment";
const component=(id,kind,state,extra={})=>({id,kind,state,enabled:true,installed:"0.1.0",name:{ru:id,en:id},...extra});
async function fixture(online,printer="idle"){
 const nodes={},labels=[el("span",{label:"lastCheck"})],table={tHead:el("thead"),tBodies:[el("tbody")]};
 const find=k=>nodes[k]??=k==="table"?table:el();
 const card={querySelector:find},dialogHost=el();
 const body={closest:()=>card,querySelector:find,querySelectorAll:s=>s==="[data-label]"?labels:[]};
 const calls=[],timers=[];let starts=0,ends=0,confirms=0;
 let response={server_online:online,can_check:online,can_verify:true,can_apply:online&&printer==="idle",can_toggle:printer==="idle",can_recover:false,
  busy:false,helper_available:true,printer_state:printer,release:"0.51.0-dev",
  components:[component(mainId,"extension","update",{parent:moduleId,available:"0.2.0"}),
   component("x4.module.home","module","current",{protected:true}),component("x4.core","component","current",{protected:true}),
   component(moduleId,"module","current"),component("x4.extension.future","extension","development",{parent:moduleId,enabled:false,installed:null}),
   component("x4.extension.screen","extension","disabled",{parent:moduleId,enabled:false,own_disabled:true}),
   component("x4.extension.rdp","extension","repair",{parent:moduleId})]};
 const ctx=vm.createContext({document:{querySelector:()=>body,createElement:tag=>el(tag),documentElement:{lang:"ru"},body:dialogHost,addEventListener(){}},
  MutationObserver:class{observe(){}},window:{confirm(){confirms++;return true}},
  setTimeout:f=>(timers.push(f),timers.length),clearTimeout(){},
  x4StartProgress:()=>{starts++;return {step(){},finish(){ends++}}},
  fetch:async(path,options)=>{calls.push([path,options]);const action=options?.headers?.["X-X4-Action"];return {ok:true,json:async()=>path.endsWith("status")?response:action==="selection"?{ids:JSON.parse(options.body).ids,release:response.release}:{accepted:true}}}
 });
 vm.runInContext(code,ctx);await tick();
 return {calls,nodes,table,labels,timers,dialogHost,get starts(){return starts},get ends(){return ends},get confirms(){return confirms},setResponse(v){response=v},row(id){return table.tBodies[0].children.find(x=>x.dataset.componentId===id)}};
}
const offline=await fixture(false);
assert.equal(offline.calls.filter(x=>x[0].endsWith("action")).length,0);
assert.equal(offline.nodes["[data-update-check]"].disabled,true);
assert.equal(offline.nodes["[data-update-check]"].textContent,"OFFLINE");
assert.equal(offline.nodes['[data-update-action="update"]'].disabled,true);
assert.equal(offline.labels[0].textContent,"Последняя проверка");

assert.equal(offline.confirms,0);
const printing=await fixture(true,"printing");
assert.equal(printing.calls.filter(x=>x[0].endsWith("action")).length,1);
assert.equal(printing.calls[1][1].headers["X-X4-Action"],"check");
assert.equal(printing.nodes['[data-update-action="update"]'].disabled,true);
assert.equal(printing.starts,1);
const active=await fixture(true);await active.timers.at(-1)();await tick();
assert.deepEqual(active.table.tBodies[0].children.slice(0,3).map(x=>x.dataset.componentId),["x4.core","x4.module.home",moduleId]);
assert.equal(active.row("x4.extension.future").children[0].children[0].disabled,true);
assert.equal(active.row("x4.extension.future").children[4].children[0].textContent,"В разработке");
assert.equal(active.row("x4.extension.screen").children[5].children[0].disabled,true);
assert.equal(active.nodes['[data-update-action="update"]'].disabled,true);
const cell=active.row(mainId).children[5].children[0];cell.checked=true;cell.onchange();await tick();
assert.equal(active.calls.at(-1)[1].headers["X-X4-Action"],"selection");
assert.equal(active.nodes['[data-update-action="update"]'].disabled,false);
const applying=active.nodes['[data-update-action="update"]'].onclick();
await tick();
const modal=active.dialogHost.children.at(-1);
assert.equal(modal.open,true);modal.children.at(-1).children.at(-1).onclick();await applying;
assert.equal(active.calls.at(-1)[1].headers["X-X4-Action"],"update");
assert.deepEqual(JSON.parse(active.calls.at(-1)[1].body),{confirm:true,ids:[mainId],confirmed:[mainId],release:"0.51.0-dev"});
assert.equal(active.confirms,0);assert.equal(active.starts,2);
console.log("Maintenance table: order, disabled/development rows, selected update, OFFLINE and printer guard OK");
