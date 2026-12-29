import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
const code=readFileSync(process.argv[2],"utf8");
const profile={manufacturer:{id:"artillery",name:"Artillery"},models:[{id:"x4-pro",name:"Sidewinder X4 Pro"},{id:"x4-plus",name:"Sidewinder X4 Plus"},{id:"other",name:"Other model"}]};
const other={manufacturer:{id:"other",name:"Other"},models:[{id:"other",name:"Other model"}]};
let selected=null, detected={manufacturer:"artillery",model:"x4-pro"}, z=260;
const elements=[], handlers={};
function el(tag){
  let value="";
  const element={tagName:tag.toUpperCase(),children:[],textContent:"",hidden:false,attrs:{},
    classList:{toggle(name,on){element[name]=on},add(name){element[name]=true}},
    setAttribute(k,v){this.attrs[k]=v},removeAttribute(k){delete this.attrs[k]},append(...nodes){this.children.push(...nodes)},prepend(node){this.children.unshift(node)},
    replaceChildren(...nodes){this.children=nodes;value=nodes[0]?.value||""},
    insertBefore(node){this.children.unshift(node)},get options(){return this.children},
    get value(){return value},set value(v){value=v},querySelector(){return actions}};
  elements.push(element);return element;
}
const home=el("section"),top=el("header"),actions=el("div"),diagnostic=el("input"),printerHeading=el("h2");
const document={documentElement:{lang:"ru"},hidden:false,querySelector:q=>q.includes("home")?home:top,createElement:el,getElementById:id=>id==="report-model"?diagnostic:id==="board-name"?printerHeading:null,addEventListener:(k,fn)=>handlers[k]=fn};
const location={hash:"#system"};
async function fetch(url,options){
  assert.equal(url,"/api/printer-model");
  if(options?.method==="POST"){let body=JSON.parse(options.body);assert.equal(body.confirm,true);selected={manufacturer:body.manufacturer,model:body.model};}
  const status=!selected?"unselected":selected.model==="other"?"other":!detected?"unknown":selected.model===detected.model?"match":"mismatch";
  return {ok:true,json:async()=>({profiles:[profile,other],selected,detected,z_max:z,status})};
}
runInNewContext(code,{document,location,fetch,window:{addEventListener:(k,fn)=>handlers[k]=fn},MutationObserver:class{observe(){}}});
const tick=()=>new Promise(resolve=>setImmediate(resolve));
await tick();
const header=elements.find(e=>e.className==="printer-model-title"), picker=elements.find(e=>e.id==="printer-model-picker"), maker=elements.find(e=>e.id==="printer-manufacturer"), model=elements.find(e=>e.id==="printer-model"), confirm=elements.find(e=>e.className==="secondary-button");
assert.equal(header['printer-model-required'],true);
assert.equal(printerHeading.textContent,"Принтер");
assert.equal(picker.children[0].children[0]['printer-model-required'],true);
assert.equal(confirm.type,"button");assert.ok(!elements.some(e=>e.tagName==="FORM"));
assert.equal(location.hash,"#home");assert.equal(picker.hidden,false);assert.equal(maker.value,"artillery");assert.equal(model.value,"x4-pro");
confirm.onclick();await tick();assert.equal(picker.hidden,true);assert.equal(header.textContent,"Artillery X4 Pro");assert.equal(printerHeading.textContent,"Artillery X4 Pro");assert.equal(header["printer-model-required"],false);assert.equal(picker.children[0].children[0]["printer-model-required"],false);assert.equal(diagnostic.value,"x4-pro");assert.equal(header["printer-model-warning"],false);assert.equal(header["printer-model-match"],true);
detected={manufacturer:"artillery",model:"x4-plus"};z=400;handlers.visibilitychange();await tick();assert.equal(header["printer-model-warning"],true);assert.equal(header.textContent,"Artillery X4 Pro");assert.equal(picker.hidden,true);assert.equal(diagnostic.value,"");
location.hash="#system";header.onclick();assert.equal(location.hash,"#home");assert.equal(picker.hidden,false);model.value="x4-plus";confirm.onclick();await tick();assert.equal(header["printer-model-warning"],false);
detected=null;z=null;handlers.visibilitychange();await tick();assert.equal(header["printer-model-warning"],true);assert.equal(header.textContent,"Artillery X4 Plus");
header.onclick();maker.value="other";maker.onchange();assert.equal(model.value,"other");confirm.onclick();await tick();
assert.equal(header.textContent,"Unknown");assert.equal(header["printer-model-other"],true);assert.equal(header["printer-model-warning"],false);assert.equal(diagnostic.value,"");
header.onclick();maker.value="artillery";maker.onchange();model.value="other";confirm.onclick();await tick();assert.equal(header["printer-model-other"],true);
console.log("Direct click, first selection, match, mismatch, missing data, other manufacturer/model and header navigation OK");
