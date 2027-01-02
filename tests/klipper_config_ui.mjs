import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const folder=new URL('../core/modules/klipper_config/klipper_config_backup/',import.meta.url);
const ru=JSON.parse(readFileSync(new URL('languages/ru.json',folder),'utf8'));
const en=JSON.parse(readFileSync(new URL('languages/en.json',folder),'utf8'));
class Element {
  constructor(tag){this.tag=tag;this.children=[];this.textContent='';this.hidden=false;this.disabled=false;}
  append(...nodes){this.children.push(...nodes)}
  setAttribute(){}
  all(tag){return this.children.flatMap(n=>n instanceof Element?[...(n.tag===tag?[n]:[]),...n.all(tag)]:[])}
}
const panel=new Element('div'),heading=new Element('h2'),body=new Element('div');
const page={classList:{contains:()=>true}};
const card={querySelector:s=>s==='h2'?heading:body,closest:()=>page};
panel.closest=()=>card;
const root={lang:'ru'},actions=[];
const data={snapshots:{count:2,bytes:1024,last:'2027-01-02.10-00-00'},current:{count:3,bytes:2048},stored:{count:4,bytes:4096},printer_state:'idle'};
const context={document:{querySelector:()=>panel,createElement:t=>new Element(t),createTextNode:t=>t,documentElement:root},
  MutationObserver:class{observe(){}},setInterval:()=>{},fetch:async(url,options)=>{
    actions.push(options.headers['X-X4-Action']);
    return {ok:true,json:async()=>({...data,result:{moved:3,duplicates:0,renamed:0,errors:0}})};
  }};
const code=readFileSync(new URL('init.js',folder),'utf8').replace('/*component-locales*/',JSON.stringify({ru,en}));
runInNewContext(code,context);
await new Promise(resolve=>setImmediate(resolve));
const groups=panel.all('section');
assert.equal(groups.length,2);
assert.equal(groups[0].all('h3')[0].textContent,ru.configTitle);
assert.equal(groups[1].all('h3')[0].textContent,ru.printerTitle);
assert.equal(groups[0].all('button')[0].textContent,'Создать резервную копию настроек Klipper');
assert.equal(groups[1].all('button')[0].textContent,'Перенести файлы printer-YYYYMMDD_HHMMSS.cfg в хранилище');
assert.ok(groups[0].all('p').some(p=>p.textContent.endsWith('/Дата.Время/')));
assert.ok(groups[1].all('p').some(p=>p.textContent.endsWith('/printer-cfg/')));
assert.equal(groups[0].all('span')[0].textContent,'2 · 1.0 KiB');
assert.equal(groups[1].all('span')[0].textContent,'3 · 2.0 KiB');
assert.equal(groups[1].all('span')[1].textContent,'4 · 4.0 KiB');
await groups[0].all('button')[0].onclick();
await groups[1].all('button')[0].onclick();
assert.deepEqual(actions,['klipper-config-list','klipper-config-backup','klipper-config-transfer']);
console.log('Klipper config: sections, names, storage paths, counts and independent actions');
