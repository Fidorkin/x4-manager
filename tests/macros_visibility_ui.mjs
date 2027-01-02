import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
const cards=["x4-pro","x4-plus","m1-pro"].map(model=>({hidden:true,dataset:{macrosModel:model},attributes:new Set(),toggleAttribute(key,active){if(active)this.attributes.add(key);else this.attributes.delete(key)}}));
const nodes={h2:{},p:{},button:{}};
const warning={hidden:true,querySelector:name=>nodes[name]};
const document={querySelectorAll:()=>cards,getElementById:()=>warning};
let opened=0;
const context={document};
runInNewContext(readFileSync(new URL("../core/printer_selection/macros_visibility.js",import.meta.url),"utf8"),context);
const paint=(model,status,failed=false)=>context.x4PaintSelectedMacros(model?{selected:{manufacturer:"artillery",model},status}:null,failed,model,x=>x,()=>opened++);
for(const [model,status,failed,visible,showWarning] of [
 [null,"unselected",false,[],false],
 ["x4-pro","match",false,["x4-pro"],false],
 ["x4-pro","mismatch",false,["x4-pro"],true],
 ["x4-pro","unknown",false,["x4-pro"],true],
 ["x4-plus","match",false,["x4-plus"],false],
 ["m1-pro","unknown",false,["m1-pro"],true],
 ["m1-pro","unknown",true,["m1-pro"],true],
 ["other","other",false,[],false],
 ["x4-plus","mismatch",false,["x4-plus"],true],
 ["x4-plus","match",false,["x4-plus"],false],
]){
 paint(model,status,failed);assert.deepEqual(cards.filter(x=>!x.hidden).map(x=>x.dataset.macrosModel),visible);assert.equal(!warning.hidden,showWarning);
 assert.deepEqual(cards.filter(x=>x.attributes.has("data-macros-active")).map(x=>x.dataset.macrosModel),visible);
 if(showWarning){nodes.button.onclick();assert.ok(opened);}
}
console.log("Macros: saved selection, unknown, mismatch, failed verification, automatic warning removal");
