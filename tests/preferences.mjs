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
let accept=true,reloads=0,failKey;
const context={
  document:{
    documentElement:{lang:"en"},
    createElement(tag){
      const node={tag,append(){},setAttribute(){}};
      nodes.push(node);
      return node;
    },
    querySelector(){return {append(){}}},
    querySelectorAll(){return ["en","ru"].map(language=>({dataset:{language}}))}
  },
  MutationObserver:class {observe(){}},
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
