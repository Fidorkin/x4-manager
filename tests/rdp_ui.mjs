import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const make=(tag,textContent)=>({tag,textContent,style:{},children:[],
  append(...els){this.children.push(...els);this.lastChild=els.at(-1)},
  replaceChildren(...els){this.children=els},setAttribute(){}});
const section=make('div'), calls=[];
const candidate={known_pattern:true,can_repair:true,service:'failed',log:'missing',port_listening:false};
const responses=[candidate,{ok:false},candidate,{ok:true},{service:'active',log:'present',port_listening:true}];
const fetch=async(url,params)=>{
  assert.equal(url,'/api/components');
  const action=params.headers['X-X4-Action'];calls.push(action);
  assert.equal(params.body,action==='rdp-check'?'{}':'{"confirm":true}');
  return {ok:true,json:async()=>responses.shift()};
};
vm.runInNewContext(fs.readFileSync(new URL('../core/modules/system/rdp/client.js',import.meta.url),'utf8'),
  {make,section,card:{},id:'system-rdp',label:ru=>ru,fetch});
const [check,fix]=section.children[0].children;
assert.equal(fix.hidden,true);
await Promise.all([check.onclick(),check.onclick()]);
assert.equal(fix.hidden,false);
assert.equal(fix.textContent,'Исправить');
await fix.onclick();
assert.equal(fix.textContent,'Исправить повторно');
await fix.onclick();
assert.equal(fix.hidden,true);
assert.deepEqual(calls,['rdp-check','rdp-repair','rdp-check','rdp-repair','rdp-check']);

const absent={package:'absent',can_install:true,can_remove:false};
const installed={package:'installed',can_remove:true,can_repair:true,service:'failed'};
responses.push(absent,{ok:true},installed,{ok:true},absent);
const install=section.children[0].children[2],remove=section.children[0].children[4];
await check.onclick();
assert.equal(install.hidden,false);
assert.equal(remove.hidden,true);
await install.onclick();
assert.equal(install.hidden,true);
assert.equal(remove.hidden,false);
await remove.onclick();
assert.equal(install.hidden,false);
assert.deepEqual(calls.slice(-5),['rdp-check','rdp-install','rdp-check','rdp-remove','rdp-check']);
responses.push({package:'absent',repositories:'legacy',can_install:false,can_repositories:true},{ok:true},{package:'absent',repositories:'archive',can_install:true,can_repositories:false});

const pending=check.onclick();
assert.equal(check.disabled,true);
assert.match(check.className,/busy/);
await pending;
assert.equal(check.disabled,false);
const reason=section.children[1].children.find(node=>node.className==="rdp-repository-reason");
assert.match(reason.textContent,/Сначала исправьте/);
const repositories=reason.children[0];
assert.equal(repositories.hidden,false);
assert.equal(install.hidden,false);assert.equal(install.disabled,true);
await repositories.onclick();
assert.equal(repositories.hidden,true);
assert.equal(install.hidden,false);
assert.deepEqual(calls.slice(-3),['rdp-check','rdp-repositories','rdp-check']);

// Live stream reports only real received phase messages, including split chunks.
const phaseSection=make('div'),received=[];
let releaseOperation;
let reads=0;
let steps=0,ends=0;
const phaseFetch=async(url,params)=>{
  const action=params.headers['X-X4-Action'];
  if(action==='rdp-check')return {ok:true,json:async()=>({package:'absent',can_install:true})};
  assert.equal(action,'rdp-install');
  assert.equal(params.headers.Accept,'application/x-ndjson');
  const chunks=['{"stage":"down','load"}\n{"stage":"unpack"}\n','{"stage":"configure"}\n','{"stage":"verify"}\n','{"result":{"ok":true}}\n'];
  return {ok:true,headers:{get:()=>'application/x-ndjson'},body:{getReader:()=>({
    async read(){
      if(reads===0)await new Promise(r=>releaseOperation=r);
      const msg=chunks[reads++];
      if(msg===undefined)return {done:true};
      if(reads>1)received.push(phaseSection.children[0].children[5].textContent);
      return {value:new TextEncoder().encode(msg),done:false};
    },releaseLock(){}
  })}};
};
vm.runInNewContext(fs.readFileSync(new URL('../core/modules/system/rdp/client.js',import.meta.url),'utf8'),
  {make,section:phaseSection,card:{},id:'system-rdp',label:ru=>ru,fetch:phaseFetch,TextDecoder,x4StartProgress:()=>({step(){steps++},finish(){ends++}})});
const [phaseCheck,,phaseInstall,,,phaseStatus]=phaseSection.children[0].children;
await phaseCheck.onclick();
const phasePending=phaseInstall.onclick();
await new Promise(resolve=>setImmediate(resolve));
assert.equal(phaseStatus.hidden,false);
assert.equal(phaseStatus.textContent,'Проверка состояния…');
releaseOperation();
await phasePending;
assert.ok(steps>=4);assert.equal(ends,2);
assert.ok(received.includes('Распаковка пакетов…'));
assert.ok(received.includes('Установка и настройка пакетов…'));
assert.ok(received.includes('Проверка результата…'));
assert.equal(phaseStatus.hidden,true);

// After removal an absent package must always have a visible Install control,
// even when an actual safety condition prevents it from being used.
responses.push({package:'installed',can_remove:true},{ok:true},{package:'absent',unit:'loaded',port_listening:false,can_install:false});
await check.onclick();
await remove.onclick();
assert.equal(install.hidden,false);
assert.equal(install.disabled,true);
assert.ok(section.children[1].children.some(node=>node.textContent.includes('Установка недоступна')));
responses.push({package:'absent',unit:'masked',debian_removal_mask:true,port_listening:false,can_install:true});
await check.onclick();
assert.equal(install.hidden,false);
assert.equal(install.disabled,false);
assert.ok(!section.children[1].children.some(node=>node.textContent.includes('Штатная блокировка Debian')));
responses.push({package:'absent',unit:'masked',debian_removal_mask:false,port_listening:false,can_install:false});
await check.onclick();
assert.equal(install.disabled,true);
assert.ok(section.children[1].children.some(node=>node.textContent.includes('маска удаления Debian не подтверждена')));

// Offline guidance stays beside the disabled Install button, not in the report.
const offlineHint=section.children[0].children[3];
assert.equal(offlineHint.hidden,true);
responses.push({package:'absent',repositories:'archive',blocked_reason:'offline',unit:'masked',debian_removal_mask:true,can_install:false});
await check.onclick();
assert.equal(install.hidden,false);
assert.equal(install.disabled,true);
assert.equal(offlineHint.hidden,false);
assert.equal(offlineHint.textContent,'Включите ONLINE для загрузки пакетов.');
assert.deepEqual(section.children[1].children.map(node=>node.textContent),['XRDP: Не установлен']);
responses.push({package:'installed',repositories:'archive',blocked_reason:'offline',can_remove:true,service:'active',port_listening:true});
await check.onclick();
assert.equal(install.hidden,true);
assert.equal(offlineHint.hidden,true);
assert.ok(!section.children[1].children.some(node=>node.textContent.includes('архивные репозитории')||node.textContent.includes('ONLINE')));
responses.push({package:'absent',repositories:'archive',can_install:true});
await check.onclick();
assert.equal(offlineHint.hidden,true);
assert.equal(install.disabled,false);
assert.deepEqual(section.children[1].children.map(node=>node.textContent),['XRDP: Не установлен']);

// A running XRDP with missing boot protection must expose the actual fault.
const healthy={package:'installed',debian:'10',log_mount:'/dev/zram1',user:'xrdp',group:'xrdp',service:'active',log:'present',port_listening:true,persistent_candidate:true};
responses.push({...healthy,boot_log_fix:'absent',can_repair:true},{ok:true},{...healthy,boot_log_fix:'installed',can_repair:false});
await check.onclick();
assert.equal(fix.hidden,false);
let protection=section.children[1].children.find(n=>n.tag==='dl').children.at(-1);
assert.equal(protection.children[1].children[0].className,'status-pill status-bad');
await fix.onclick();
assert.equal(fix.hidden,true);
protection=section.children[1].children.find(n=>n.tag==='dl').children.at(-1);
assert.equal(protection.children[1].children[0].className,'status-pill status-good');

// A successful helper response alone is not proof of persistent repair.
responses.push({...healthy,boot_log_fix:'absent',can_repair:true},{ok:true},{...healthy,boot_log_fix:'absent',can_repair:true});
await check.onclick();
await fix.onclick();
assert.equal(fix.hidden,false);
assert.equal(fix.textContent,'Исправить повторно');
responses.push({...healthy,boot_log_fix:'installed',can_repair:false});
await check.onclick();
assert.equal(fix.hidden,true);
assert.ok(!section.children[1].children.some(node=>node.textContent.includes('Исправление не подтверждено')));
