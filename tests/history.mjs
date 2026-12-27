import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
import assert from "node:assert/strict";
const source=readFileSync(process.argv[2],"utf8");
const start=source.indexOf(";(() => {\n  const components=");
assert.ok(start>0);
assert.ok(!source.includes('button.textContent = data.version'));
const script=source.slice(start,source.indexOf("\n})();",start)+6);
function node(){
  return {children:[],style:{},textContent:"",setAttribute(k,v){this[k]=v},addEventListener(k,v){this[k]=v},
    append(...nodes){this.children.push(...nodes)},replaceChildren(...nodes){this.children=nodes},
    showModal(){this.open=true},close(){this.open=false},closest(){return null}};
}
const button=node(),moduleButton=node(),body=node();
const card={dataset:{orderId:"system-klipper"},querySelector:()=>({textContent:"Klipper"})};
button.closest=()=>card;
const document={...node(),documentElement:{lang:"ru"},body,createElement:node,
  querySelectorAll:()=>[button,moduleButton],querySelector:q=>q===".page.active"?{dataset:{view:"equipment"}}:{textContent:"Оборудование"}};
runInNewContext(script,{document});
const dialog=body.children[0];
const content=(n=dialog)=>[n.textContent,...n.children.map(content)].join(" ");
assert.equal(button.textContent,"v0.1.14-dev");
button.click({stopPropagation(){}});
assert.ok(dialog.open);
assert.match(content(),/Klipper · История версий/);
assert.match(content(),/Дата переноса ·\s+2026-12-14/);
assert.match(content(),/v0.1.14-dev · Текущая версия/);
assert.match(content(),/2026-12-27/);
assert.match(content(),/v0.1.13-dev/);
dialog.children[0].children[1].onclick();
assert.equal(dialog.open,false);
moduleButton.keydown({key:"Enter",preventDefault(){}});
assert.match(content(),/Оборудование · История версий/);
assert.match(content(),/v0.1.3 · Текущая версия/);
assert.ok(!content().includes("Klipper"));
document.documentElement.lang="de";
document["x4-components-synced"]({detail:{items:{"system-klipper":{version:"0.2.0",history:[
 {version:"0.1.9",notes:{en:"English fallback"}}
]}}}});
button.click({stopPropagation(){}});
assert.match(content(),/v0.2.0 · Current version/);
assert.match(content(),/English fallback/);
assert.match(content(),/Date unavailable/);
assert.ok(!content().includes("2026-12-14"));
