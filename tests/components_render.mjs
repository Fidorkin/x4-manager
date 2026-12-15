import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
import assert from "node:assert/strict";

const source=readFileSync(process.argv[2],"utf8");
const marker=source.indexOf('const dependencyLabels=');
const first=source.lastIndexOf(';(() => {',marker);
const end=source.indexOf('\n})();',marker);
assert.ok(marker>0&&first>=0&&end>marker);
const pending=[];
function node(tag){
  return {
    tag,children:[],
    append(...items){this.children.push(...items)},
    replaceChildren(){this.children=[]},
    setAttribute(){}
  };
}
const panel=node("section");
const document={documentElement:{lang:"ru"},querySelector:()=>panel,createElement:node};
let onLanguage;
runInNewContext(source.slice(first,end+6),{
  document,JSON,sessionStorage:{getItem:()=>null},
  MutationObserver:class {constructor(callback){onLanguage=callback} observe(){}},
  fetch:()=>new Promise((resolve,reject)=>pending.push({resolve,reject}))
});
const box=panel.children[0];
const [summary,feedback,content]=box.children;
const reply=index=>pending[index].resolve({
  ok:true,status:200,json:async()=>({rows:[],factory:false})
});
box.open=true;
const initial=box.ontoggle();
document.documentElement.lang="en";
const en=onLanguage();
reply(1);
await en;
assert.match(summary.textContent,/Modules, extensions and trash/);
assert.equal(content.children.length,1);
assert.equal(content.children[0].children[1].textContent,"Create module");
reply(0);
await initial;
assert.equal(content.children.length,1);

const stale=box.ontoggle();
const fresh=onLanguage();
reply(3);
await fresh;
pending[2].reject(Error("obsolete network error"));
await stale;
assert.equal(feedback.textContent,"");

const closing=box.ontoggle();
box.open=false;
await box.ontoggle();
reply(4);
await closing;
assert.equal(content.children.length,0);
