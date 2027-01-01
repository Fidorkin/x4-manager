import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
const root=new URL("../core/modules/equipment/emmc/",import.meta.url);
const read=name=>readFileSync(new URL(name,root),"utf8");
const panel={items:[],append(...items){this.items.push(...items)}};
function el(tag,text="",className=""){return {tag,text,className,append(){},setAttribute(){}};}
const context={panel,el,label:(ru,en)=>ru,formatStorageBytes:()=>"-",formatUnallocatedBytes:()=>"-",
  checked:{health:{filesystem_errors:0,kernel_error_events:0}},busy:false,statusText:()=>"",
  selected:new Set(),opened:false,categoryEnabled:false,btn:(name,fn)=>({name,fn}),
  size:String};
runInNewContext(read("diagnostics/client.js"),context);
context.renderDiagnostics();
assert.ok(panel.items.some(x=>x.text.includes("ext4: 0")));
assert.ok(panel.items.some(x=>x.text.includes("ядра: Не обнаружены")));
context.checked={health:{filesystem_errors:4,kernel_error_events:null}};
panel.items=[];context.renderDiagnostics();
assert.ok(panel.items.some(x=>x.text.includes("ext4: 4")));
assert.ok(panel.items.some(x=>x.text.includes("ядра: Нет данных")));
runInNewContext(read("cleanup/client.js"),context);
context.checked={cache_policy:{managed:"absent",disabled:false},can_change_cache_policy:true,files:[]};
panel.items=[];context.renderCleanup();
assert.ok(!panel.items.some(x=>x.name==="Не создавать кэш"||x.name==="Вернуть настройку APT"));
context.checked={cache_policy:{managed:"managed",disabled:true},can_change_cache_policy:true,files:[]};
panel.items=[];context.renderCleanup();
assert.ok(panel.items.some(x=>x.name==="Вернуть настройку APT"));
context.checked={cache_policy:{managed:"conflict",disabled:false},can_change_cache_policy:true,files:[]};
panel.items=[];context.renderCleanup();
assert.ok(!panel.items.some(x=>x.name==="Не создавать кэш"));
context.checked={mode:"recommended",reserve_bytes:167772160,plan_status:"nothing_to_expand"};
runInNewContext(read("partition/client.js"),context);panel.items=[];context.renderPartition();
assert.ok(panel.items.some(x=>x.text.includes("Системный резерв сохранён")));
context.checked={plan_status:"missing_growpart"};panel.items=[];context.renderPartition();
assert.ok(panel.items.some(x=>x.text.includes("cloud-guest-utils")));
console.log("eMMC maintenance UI: actual counts, unavailable logs, restore-only cache control, reserve and growpart explanation");
