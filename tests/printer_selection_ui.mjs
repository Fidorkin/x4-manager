import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
const root=new URL("../core/printer_selection/",import.meta.url);
const labels=Object.fromEntries(["ru","en"].map(lang=>[lang,JSON.parse(readFileSync(new URL("languages/"+lang+".json",root),"utf8"))]));
const code="const X4PrinterSelectionLabels="+JSON.stringify(labels)+";\n"+["modal.js","macros_visibility.js","client.js"].map(p=>readFileSync(new URL(p,root),"utf8")).join("\n");
const profile={manufacturer:{id:"artillery",name:"Artillery"},models:[{id:"x4-pro",name:"Sidewinder X4 Pro"},{id:"x4-plus",name:"Sidewinder X4 Plus"},{id:"m1-pro",name:"M1 Pro"},{id:"other",name:"Other model"}]};
const other={manufacturer:{id:"other",name:"Other"},models:[{id:"other",name:"Other model"}]};
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function session(saved=null,detected={manufacturer:"artillery",model:"x4-pro"}){
 let selected=saved, z=detected?.model==="x4-plus"?400:260,offline=false;
 const elements=[],handlers={};
 function el(tag){
  let value="";
  const element={tagName:tag.toUpperCase(),children:[],textContent:"",hidden:false,attrs:{},dataset:{},open:false,events:{},
   classList:{toggle(name,on){element[name]=on},add(name){element[name]=true}},
   setAttribute(k,v){this.attrs[k]=v},append(...nodes){this.children.push(...nodes)},
   replaceChildren(...nodes){this.children=nodes;value=nodes[0]?.value||""},
   insertBefore(node){this.children.unshift(node)},get options(){return this.children},
   get value(){return value},set value(v){value=v},querySelector(){return actions},
   showModal(){this.open=true},close(){this.open=false;this.events.close?.()},addEventListener(k,fn){this.events[k]=fn}};
  elements.push(element);return element;
 }
 const body=el("body"),top=el("header"),actions=el("div"),diagnostic=el("input");
 const document={documentElement:{lang:"ru"},hidden:false,body,querySelector:()=>top,createElement:el,getElementById:id=>id==="report-model"?diagnostic:null,addEventListener:(k,fn)=>handlers[k]=fn};
 const location={hash:"#system"};
 async function fetch(url,options){
  assert.equal(url,"/api/printer-model");
  if(offline)throw Error("network");
  if(options?.method==="POST"){let body=JSON.parse(options.body);assert.equal(body.confirm,true);selected={manufacturer:body.manufacturer,model:body.model};}
  const status=!selected?"unselected":selected.model==="other"?"other":!detected?"unknown":selected.model===detected.model?"match":"mismatch";
  const observation={board:"Makerbase MKS PI",klipper_state:"ready",kinematics:"cartesian",z_max:z};
  const checks=Object.fromEntries(["x4-pro","x4-plus"].map(model=>{
   const match=!detected?"unknown":detected.model===model?"match":"mismatch";
   return [model,{status:match,rows:[{id:"board",actual:observation.board,expected:"Makerbase MKS PI",status:"match"},{id:"klipper",actual:"ready",expected:"ready",status:"match"},{id:"kinematics",actual:"cartesian",expected:"cartesian",status:"match"},{id:"z_max",actual:z,expected:model==="x4-pro"?"100–300":">300–600",status:match}]}];
  }));
  return {ok:true,json:async()=>({profiles:[profile,other],selected,detected,z_max:z,status,checks,observation})};
 }
 runInNewContext(code,{document,location,fetch,window:{addEventListener:(k,fn)=>handlers[k]=fn},MutationObserver:class{observe(){}}});
 const find=key=>elements.find(e=>e.id===key||e.className===key);
 return {header:find("printer-model-title"),dialog:find("printer-model-picker"),maker:find("printer-manufacturer"),model:find("printer-model"),confirm:elements.filter(e=>e.className==="secondary-button")[1],retry:elements.filter(e=>e.className==="secondary-button")[0],overall:find("printer-model-overall"),checks:find("printer-model-checks"),location,diagnostic,handlers,select:()=>selected,setDetected(value){detected=value;z=value?.model==="x4-plus"?400:value?260:null;},setOffline(value){offline=value}};
}
let s=session();await tick();
assert.equal(s.dialog.tagName,"DIALOG");assert.equal(s.dialog.open,true);assert.equal(s.location.hash,"#system");
assert.equal(s.maker.value,"artillery");assert.equal(s.model.value,"x4-pro");assert.equal(s.overall.dataset.status,"match");assert.equal(s.checks.children.length,4);
assert.equal(s.select(),null);
const modalBody=s.dialog.children[1].children;
assert.deepEqual(modalBody.map(node=>node.className||node.tagName),["printer-model-status","printer-model-status","printer-model-form","printer-model-actions","H3","printer-model-checks","printer-model-overall"]);
s.model.value="x4-plus";s.model.onchange();assert.equal(s.overall.dataset.status,"mismatch");assert.equal(s.checks.children[3].children[1].dataset.status,"mismatch");assert.equal(s.select(),null);
s.model.value="x4-pro";s.model.onchange();s.confirm.onclick();await tick();assert.equal(s.dialog.open,false);assert.equal(s.header.textContent,"Artillery X4 Pro");assert.equal(s.diagnostic.value,"x4-pro");
s.setDetected({manufacturer:"artillery",model:"x4-plus"});s.handlers.visibilitychange();await tick();assert.equal(s.dialog.open,false);assert.equal(s.header["printer-model-warning"],true);
s.handlers.pageshow({persisted:true});await tick();assert.equal(s.dialog.open,true);assert.equal(s.model.value,"x4-pro");s.model.value="x4-plus";s.confirm.onclick();await tick();assert.equal(s.header.textContent,"Artillery X4 Plus");
s.header.onclick();assert.equal(s.dialog.open,true);assert.equal(s.location.hash,"#system");s.dialog.close();assert.equal(s.dialog.open,false);
s=session({manufacturer:"artillery",model:"x4-pro"});await tick();assert.equal(s.dialog.open,false);
s=session({manufacturer:"artillery",model:"x4-plus"});await tick();assert.equal(s.dialog.open,true);assert.equal(s.model.value,"x4-plus");
s=session({manufacturer:"artillery",model:"x4-pro"},null);await tick();assert.equal(s.dialog.open,true);assert.equal(s.overall.dataset.status,"unknown");
s.maker.value="other";s.maker.onchange();assert.equal(s.model.value,"other");s.confirm.onclick();await tick();assert.equal(s.dialog.open,false);assert.equal(s.header.textContent,"Unknown");
s.handlers.pageshow({persisted:true});await tick();assert.equal(s.dialog.open,true);
s.dialog.close();s.setOffline(true);s.handlers.pageshow({persisted:true});await tick();assert.equal(s.dialog.open,true);assert.equal(s.confirm.disabled,true);s.setOffline(false);s.retry.onclick();await tick();assert.equal(s.confirm.disabled,false);
console.log("Modal: first entry, saved match/mismatch, four criteria, explicit confirmation, unknown, other, retry, no navigation");
