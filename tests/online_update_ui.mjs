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
 const calls=[],timers=[];let starts=0,ends=0,confirms=0,steps=0,layoutChanges=0,logFailure=false,statusFailure=false;
 let response={server_online:online,can_check:online,can_verify:true,can_apply:online&&printer==="idle",can_toggle:printer==="idle",can_recover:false,
  busy:false,helper_available:true,printer_state:printer,last_verification:"2026-12-27T10:00:00Z",release:"0.51.0-dev",
  components:[component(mainId,"extension","update",{parent:moduleId,available:"0.2.0"}),
   component("x4.module.home","module","current",{protected:true}),component("x4.core","component","current",{protected:true}),
   component(moduleId,"module","current"),component("x4.extension.future","extension","development",{parent:moduleId,enabled:false,installed:null}),
   component("x4.extension.screen","extension","disabled",{parent:moduleId,enabled:false,own_disabled:true}),
   component("x4.extension.rdp","extension","repair",{parent:moduleId})]};
 const ctx=vm.createContext({document:{querySelector:()=>body,createElement:tag=>el(tag),documentElement:{lang:"ru"},body:dialogHost,addEventListener(){}},
  MutationObserver:class{observe(){}},window:{confirm(){confirms++;return true},X4MaintenanceLayoutChanged(){layoutChanges++}},
  setTimeout:f=>(timers.push(f),timers.length),clearTimeout(){},
  x4StartProgress:()=>{starts++;return {step(){steps++},finish(){ends++}}},
  fetch:async(path,options)=>{calls.push([path,options]);const action=options?.headers?.["X-X4-Action"];if(path.endsWith("logs")&&logFailure||path.endsWith("status")&&statusFailure)throw Error("unavailable");
    if(action==="toggle"){const {id,enabled}=JSON.parse(options.body);response={...response,components:response.components.map(row=>row.id===id?{...row,enabled,own_disabled:!enabled,state:enabled?"current":"disabled"}:row)};return {ok:true,json:async()=>({ok:true})};}
    return {ok:true,json:async()=>path.endsWith("status")?response:action==="selection"?{ids:JSON.parse(options.body).ids,release:response.release}:{accepted:true}}}
 });
 vm.runInContext(code,ctx);await tick();
 return {calls,nodes,table,labels,timers,dialogHost,get layoutChanges(){return layoutChanges},get starts(){return starts},get ends(){return ends},get confirms(){return confirms},get steps(){return steps},setResponse(v){response={...response,...v}},setLogFailure(v){logFailure=v},setStatusFailure(v){statusFailure=v},row(id){return table.tBodies[0].children.find(x=>x.dataset.componentId===id)}};
}
const offline=await fixture(false);
assert.equal(offline.calls.filter(x=>x[0].endsWith("action")).length,0);
assert.equal(offline.nodes["[data-update-check]"].disabled,true);
assert.equal(offline.nodes["[data-update-check]"].textContent,"OFFLINE");
assert.equal(offline.nodes['[data-update-action="update"]'].disabled,true);
assert.equal(offline.labels[0].textContent,"Последняя проверка");

assert.equal(offline.confirms,0);
const offToggle=offline.row(moduleId).children[0].children[0];
assert.equal(offToggle.disabled,false);
const disabling=offToggle.onclick();await tick();
let toggleModal=offline.dialogHost.children.at(-1);
assert.match(toggleModal.children[0].textContent,/^Отключить /);
assert.equal(toggleModal.children.at(-1).children.at(-1).textContent,"Подтвердить");
toggleModal.children.at(-1).children.at(-1).onclick();await disabling;
assert.equal(offline.row(moduleId).children[0].children[0]["aria-checked"],"false");
assert.equal(offline.row(moduleId).children[0].children[0].disabled,false);
const enabling=offline.row(moduleId).children[0].children[0].onclick();await tick();
toggleModal=offline.dialogHost.children.at(-1);
assert.match(toggleModal.children[0].textContent,/^Подключить /);
toggleModal.children.at(-1).children.at(-1).onclick();await enabling;
assert.equal(offline.row(moduleId).children[0].children[0]["aria-checked"],"true");
assert.equal(offline.layoutChanges,2);
assert.equal(offline.calls.filter(x=>x[1]?.headers?.["X-X4-Action"]==="check").length,0);
const printing=await fixture(true,"printing");
assert.equal(printing.calls.filter(x=>x[0].endsWith("action")).length,1);
assert.equal(printing.calls[1][1].headers["X-X4-Action"],"check");
assert.equal(printing.nodes['[data-update-action="update"]'].disabled,true);
assert.equal(printing.starts,1);
assert.equal(offline.nodes["[data-update-last]"].textContent,"—"); // Integrity-only check does not change last online check.
const active=await fixture(true);
const poll=async f=>{await f.timers.at(-1)();await tick();};
await poll(active); // worker has not published status yet
assert.equal(active.nodes["[data-update-check]"].disabled,true);
assert.equal(active.starts,1);assert.equal(active.ends,0);assert.equal(active.steps,0);
active.setResponse({busy:true,can_check:false,can_apply:false,operation:{operation:"check",phase:"checking",at:"2026-12-28T10:00:00Z"}});
await poll(active);assert.equal(active.steps,1);
active.setLogFailure(true);
await poll(active);assert.equal(active.steps,1);assert.equal(active.ends,0); // repeated status or bad log must not advance/end progress
active.setResponse({operation:{operation:"check",phase:"verifying",at:"2026-12-28T10:00:01Z"}});
await poll(active);assert.equal(active.steps,2);
active.setLogFailure(false);
active.setResponse({busy:false,can_check:true,can_apply:true,last_check:"2026-12-28T10:00:02Z",operation:{operation:"check",phase:"completed",at:"2026-12-28T10:00:02Z"}});
await poll(active);
assert.equal(active.ends,1);assert.notEqual(active.nodes["[data-update-last]"].textContent,"—");
assert.equal(active.nodes["[data-update-state]"].textContent,"Операция завершена");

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
const fast=await fixture(true);
fast.setResponse({last_check:"2026-12-28T11:00:00Z",operation:{operation:"check",phase:"completed",at:"2026-12-28T11:00:00Z"}});
await poll(fast); // Completed between polls.
assert.equal(fast.ends,1);assert.equal(fast.nodes["[data-update-check]"].disabled,false);
const absent=await fixture(true);
for(let i=0;i<6;i++)await poll(absent);
assert.equal(absent.ends,1);assert.equal(absent.nodes["[data-update-check]"].disabled,false);
assert.match(absent.nodes["[data-update-state]"].textContent,/Запуск операции не подтверждён/);
const disconnected=await fixture(true);
disconnected.setStatusFailure(true);
for(let i=0;i<3;i++)await poll(disconnected);
assert.equal(disconnected.ends,1);assert.equal(disconnected.nodes["[data-update-check]"].disabled,true);
disconnected.setStatusFailure(false);disconnected.setResponse({busy:true,operation:{operation:"check",phase:"checking"}});
await poll(disconnected);assert.equal(disconnected.starts,2);
disconnected.setResponse({busy:false,operation:{operation:"check",phase:"completed"}});
await poll(disconnected);assert.equal(disconnected.ends,2);
assert.equal(disconnected.nodes["[data-update-state]"].textContent,"Операция завершена");
console.log("Maintenance table: order, disabled/development rows, selected update, OFFLINE and printer guard OK");
