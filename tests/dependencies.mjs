import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
import assert from "node:assert/strict";
const source=readFileSync(process.argv[2],"utf8");
const ctx={document:{documentElement:{lang:"ru"}}};
runInNewContext(source.slice(source.indexOf("  const dependencyLabels="),source.indexOf("  async function send(action")),ctx);
const affected=[{inside:false,path:"modules/Печать/Датчик"},{inside:true,path:"modules/System/Klipper"}];
assert.equal(ctx.warnings([]),"");
assert.equal(ctx.warnings(affected),"Карточки этого модуля станут недоступны\n• modules/System/Klipper\nТакже перестанут работать зависимые карточки\n• modules/Печать/Датчик");
ctx.document.documentElement.lang="de";
assert.equal(ctx.warnings(affected.slice(0,1)),"Dependent cards will also stop working\n• modules/Печать/Датчик");

const start=source.indexOf('if(row.kind==="trash"){');
const end=source.indexOf('if(row.disabled)add(',start);
assert.ok(start>0&&end>start);
function trashOptions(row){
  const nodes=[];
  const append=node=>nodes.push(node);
  Object.assign(ctx,{
    row:{kind:"trash",id:"modules/Old/Klipper",...row},
    label:(_,en)=>en,
    Option:function(text,value){Object.assign(this,{text,value})},
    group:{append},actions:{append},
    el:(tag,text)=>({tag,text,value:"",options:[],setAttribute(){},add(option){this.options.push(option)}}),
    add:action=>{const btn={action};append(btn);return btn}
  });
  runInNewContext('for(const item of [1]){'+source.slice(start,end)+'}',ctx);
  return {nodes,choose:nodes.find(n=>n.tag==="select"),restore:nodes.find(n=>n.action==="restore")};
}
const renamed=trashOptions({originalModule:"modules/Renamed",restoreTargets:["modules/System"]});
assert.match(renamed.choose.options[0].text,/Renamed/);
assert.equal(renamed.restore.disabled,false);
const unavailable=trashOptions({originalModule:null,restoreTargets:["modules/System"]});
assert.equal(unavailable.restore.disabled,true);
unavailable.choose.value="modules/System";
unavailable.choose.onchange();
assert.equal(unavailable.restore.disabled,false);
const full=trashOptions({originalModule:"modules/Old",originalOccupied:true,restoreTargets:[]});
assert.equal(full.restore,undefined);
assert.ok(full.nodes.some(n=>n.action==="discard"));
