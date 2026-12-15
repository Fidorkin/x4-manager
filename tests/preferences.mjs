import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
import assert from "node:assert/strict";

const source=readFileSync(process.argv[2],"utf8");
const start=source.indexOf('  const valid=/^(x4-language');
const first=source.lastIndexOf(';(() => {',start);
const end=source.indexOf('\n})();',start);
assert.ok(first>=0&&end>start);
const nodes=[];
const store=new Map([["x4-language","en"],["x4-theme","light"]]);
const prompts=[];
const downloads=[];
let accept=true,reloads=0,failKey;
const context={
  document:{
    documentElement:{lang:"en"},
    createElement(tag){
      const node={tag,append(){},setAttribute(){},click(){}};
      nodes.push(node);
      return node;
    },
    querySelector(){return {append(){}}},
    querySelectorAll(){return ["en","ru"].map(language=>({dataset:{language}}))}
  },
  MutationObserver:class {observe(){}},
  Blob,
  URL:{createObjectURL(blob){downloads.push(blob);return "blob:test"},revokeObjectURL(){}},
  setTimeout(fn){fn()},
  localStorage:{
    getItem:key=>store.get(key)??null,
    setItem(key,value){
      if(key===failKey)throw Error("storage full");
      store.set(key,value);
    },
    removeItem:key=>store.delete(key)
  },
  confirm(question){prompts.push(question);return accept},
  location:{reload(){reloads++}}
};
// Match the enumerable keys exposed by browser Storage.
for(const key of Object.keys(context.localStorage)){
  Object.defineProperty(context.localStorage,key,{enumerable:false});
}
for(const key of ["x4-language","x4-theme","x4-manager-card-order-system","x4-manager-favorite-system-klipper","unrelated"]){
  Object.defineProperty(context.localStorage,key,{enumerable:true});
}
runInNewContext(source.slice(first,end+6),context);
const input=nodes.find(node=>node.tag==="input");
async function upload(values){
  input.files=[{size:1024,text:async()=>JSON.stringify({format:"x4-ui-1",values})}];
  await input.onchange();
}

const values={"x4-language":"de","x4-theme":"dark","x4-manager-card-order-system":'["system-klipper"]',
  "x4-manager-favorite-system-klipper":"true"};
accept=false;
await upload(values);
assert.equal(store.get("x4-theme"),"light");
assert.match(prompts.at(-1),/keep the current language/);
accept=true;
failKey="x4-manager-favorite-system-klipper";
await upload(values);
assert.equal(reloads,0);
assert.equal(store.get("x4-theme"),"light");
assert.equal(store.has("x4-manager-card-order-system"),false);
failKey=undefined;
await upload(values);
assert.equal(reloads,1);
assert.equal(store.get("x4-theme"),"dark");
assert.equal(store.get("x4-language"),"en");
assert.equal(store.get("x4-manager-favorite-system-klipper"),"true");
await upload({"x4-language":"ru"});
assert.equal(store.get("x4-language"),"ru");
assert.equal(reloads,2);

const download=nodes.find(node=>node.tag==="button");
store.set("x4-manager-card-order-system","broken order");
store.set("unrelated","keep out");
download.onclick();
assert.equal(downloads.length,1);
const exported=JSON.parse(await downloads[0].text());
assert.deepEqual(exported.values,{"x4-language":"ru","x4-theme":"dark","x4-manager-favorite-system-klipper":"true"});
assert.match(nodes.find(node=>node.tag==="p").textContent,/skipped.*1/);
await upload(exported.values);
assert.equal(reloads,3);
store.set("x4-manager-card-order-system",JSON.stringify(["a".repeat(262144)]));
download.onclick();
assert.equal(downloads.length,1);
assert.match(nodes.find(node=>node.tag==="p").textContent,/256 KiB/);
