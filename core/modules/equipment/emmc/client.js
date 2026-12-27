  function formatStorageBytes(value) {
    if (typeof value !== "number" || !isFinite(value) || value < 0) return "—";
    return (value/1073741824).toLocaleString(activeLanguage === "ru" ? "ru-RU" : "en-US",
      {minimumFractionDigits:1,maximumFractionDigits:1})+" GiB";
  }
  function updateRootStorage(storage) {
    lastRootFilesystem = storage;
    const meter=document.getElementById("root-storage-meter");
    if(!meter)return;
    const valid=storage?.mountpoint==="/"&&Number.isFinite(storage.total_bytes)&&
      Number.isFinite(storage.used_bytes)&&storage.total_bytes>0&&storage.used_bytes>=0;
    const fraction=valid?Math.min(1,storage.used_bytes/storage.total_bytes):0;
    meter.value=fraction*100;meter.hidden=!valid;
    displayValue("root-storage-percent",valid?new Intl.NumberFormat(activeLanguage,{style:"percent"}).format(fraction):"—");
    displayValue("root-storage-used",valid?formatStorageBytes(storage.used_bytes):"—");
    displayValue("root-storage-total",valid?formatStorageBytes(storage.total_bytes):"—");
    displayValue("root-storage-available",valid?formatStorageBytes(storage.available_bytes):"—");
  }
  (() => {
    const panel=document.getElementById("emmc-panel");
    if(!panel)return;
    const card=panel.closest(".card");
    const tabs=[...card.querySelectorAll("[data-emmc-tab]")];
    const label=(ru,en)=>activeLanguage==="ru"?ru:en;
    const labels={expand:["Расширение","Expansion"],clean:["Очистка","Cleanup"],diagnose:["Диагностика","Diagnostics"]};
    const el=(tag,text="",className="")=>{const e=document.createElement(tag);e.textContent=text;e.className=className;return e;};
    let active="expand",busy=false,stage="",checked=null,selected=new Set(),opened=false,feedback="",results=[];
    const request=async(action,body={})=>{
      const response=await fetch("/api/components",{method:"POST",headers:{"X-X4-Action":action,"Content-Type":"application/json"},body:JSON.stringify(body)});
      const value=await response.json();
      if(!response.ok)throw Error(value.error||"request_failed");
      return value;
    };
    const btn=(name,fn)=>{const b=el("button",name,"secondary-button");b.type="button";b.onclick=fn;return b;};
    const size=bytes=>bytes>=1e9?new Intl.NumberFormat(activeLanguage==="ru"?"ru-RU":"en-US",{maximumFractionDigits:2}).format(bytes/1e9)+" GB":new Intl.NumberFormat(activeLanguage==="ru"?"ru-RU":"en-US",{maximumFractionDigits:1}).format(bytes/1e6)+" MB";
    const statusText=status=>({
      unconfigured:label("Каталог очистки ещё не настроен.","Cleanup catalog not configured."),
      printer_or_os_unknown:label("Подтвердите модель принтера и поддерживаемый Debian.","Confirm the printer model and supported Debian."),
      unavailable:label("Нет проверенного каталога очистки.","No verified cleanup catalog."),
      maintenance_unavailable:label("Защищённое разрешение на очистку не настроено.","Protected cleanup permission is not configured."),
      invalid_catalog:label("Подпись каталога не подтверждена.","Catalog signature not verified."),
      policy_not_confirmed:label("Ревизия каталога не подтверждена защищённым помощником.","Catalog revision not confirmed by the protected helper."),
      stale:label("Сервер недоступен. Удаление заблокировано до проверки каталога.","Server unavailable. Deletion blocked until catalog is verified."),
      offline:label("Используется сохранённый проверенный каталог.","Using the saved verified catalog."),
      bundled:label("Используется встроенный проверенный каталог.","Using the built-in verified catalog.")
    }[status]||"");
    async function check(){
      if(busy)return;busy=true;stage="check";checked=null;selected.clear();opened=false;results=[];feedback="";render();
      const task=typeof x4StartProgress==="function"?x4StartProgress():null;
      try{
        if(active==="clean")checked=await request("emmc-check");
        else checked=await request(active==="expand"?"emmc-expansion-check":"emmc-diagnose");
      }catch{feedback=label("Проверка не выполнена.","Check failed.");}
      finally{task?.finish();busy=false;render();}
    }
    async function expand(){
      if(busy||!checked?.can_expand||!checked.plan?.plan_id)return;
      if(!window.confirm(label("Подтверждаю, что есть полная резервная копия eMMC на другом носителе. Расширить накопитель? Не выключайте принтер во время операции.","I have a complete eMMC backup on another device. Expand the storage? Do not power off the printer during the operation.")))return;
      const planId=checked.plan.plan_id;
      busy=true;stage="expand";feedback="";checked=null;render();
      const task=typeof x4StartProgress==="function"?x4StartProgress():null;
      try{
        const answer=await request("emmc-expand",{confirm:true,backup_confirmed:true,plan_id:planId});
        if(answer.status!=="complete"){
          feedback=label("Расширение не подтверждено. Повторите проверку состояния; не запускайте операцию вслепую. Копия таблицы: ","Expansion not verified. Check status again; do not retry blindly. Table backup: ")+(answer.backup||"—");
        }else{
          if(typeof refreshSystem==="function")refreshSystem();
        }
      }catch{feedback=label("Результат не подтверждён. Повторите проверку состояния.","Result not verified. Check status again.");}
      finally{task?.finish();busy=false;render();}
    }
    async function remove(){
      if(busy||!checked?.can_delete||!selected.size)return;
      if(!window.confirm(label("Удалить выбранные файлы безвозвратно?","Permanently delete selected files?")))return;
      const selection=Object.fromEntries(checked.files.filter(x=>selected.has(x.path)).map(x=>[x.path,x.identity]));
      busy=true;stage="remove";feedback="";results=[];render();
      const task=typeof x4StartProgress==="function"?x4StartProgress():null;
      try{
        const answer=await request("emmc-delete",{confirm:true,revision:checked.revision,selection});
        results=answer.results;
        task?.step();stage="verify";render();
        checked=await request("emmc-check");
        if(typeof refreshSystem==="function")refreshSystem();
      }catch{checked=null;feedback=label("Удаление не подтверждено. Проверьте состояние повторно.","Deletion not confirmed. Check status again.");}
      finally{selected.clear();opened=false;task?.finish();busy=false;render();}
    }
    function render(){
      tabs.forEach(b=>{b.textContent=label(...labels[b.dataset.emmcTab]);b.setAttribute("aria-selected",String(b.dataset.emmcTab===active));b.disabled=busy;});
      panel.replaceChildren();
      const actions=el("div","","emmc-actions");
      const checkButton=btn(busy?label("Выполняется…","Working…"):label("Проверить состояние","Check status"),check);checkButton.disabled=busy;actions.append(checkButton);
      if(busy){
        checkButton.className="secondary-button x4-operation-button busy";
        checkButton.setAttribute("aria-busy","true");
        const stages={check:label("Проверка накопителя…","Checking storage…"),expand:label("Расширение накопителя и проверка результата…","Expanding storage and verifying result…"),remove:label("Удаление выбранных файлов…","Removing selected files…"),verify:label("Проверка результата…","Verifying result…")};
        const phase=el("span",stages[stage]||stages.check,"x4-operation-stage");phase.setAttribute("role","status");actions.append(phase);
      }
      if(active==="expand"&&checked?.can_expand){
        const expandButton=btn(label("Расширить","Expand"),expand);
        expandButton.disabled=busy;actions.append(expandButton);
      }
      if(active==="clean"&&checked?.can_delete&&checked.files.length){
        const removeButton=btn(label("Удалить безвозвратно","Delete permanently"),remove);
        removeButton.classList.add("emmc-delete");removeButton.disabled=busy||!selected.size;actions.append(removeButton);
      }
      panel.append(actions);
      if(feedback)panel.append(el("p",feedback,"emmc-result emmc-error"));
      if(checked){
        panel.append(el("p",new Date(checked.checked_at).toLocaleString(activeLanguage==="ru"?"ru-RU":"en-US"),"emmc-result"));
        if(active==="clean"){
          const status=statusText(checked.status);if(status)panel.append(el("p",status,"emmc-result"));
          if(checked.catalog_published_at&&["offline","bundled","stale"].includes(checked.status)){
            const published=new Date(checked.catalog_published_at);
            if(!isNaN(published.getTime()))panel.append(el("p",label("Каталог: ","Catalog: ")+published.toLocaleString(activeLanguage==="ru"?"ru-RU":"en-US"),"emmc-result"));
          }
          const files=checked.files||[];
          if(!files.length&&["fresh","offline","bundled"].includes(checked.status))panel.append(el("p",label("Нет файлов для безопасного удаления.","No files for safe removal.")));
          if(files.length){
            const category=el("label","","emmc-file"),cb=el("input");cb.type="checkbox";
            cb.checked=selected.size===files.length;cb.indeterminate=selected.size>0&&!cb.checked;cb.disabled=!checked.can_delete||busy;
            cb.onchange=()=>{selected=new Set(cb.checked?files.map(f=>f.path):[]);opened=cb.checked||opened;render();};
            const heading=el("span",label("Кэш индексов APT","APT index cache"));
            const toggle=btn(opened?"−":"+",()=>{opened=!opened;render();});
            category.append(cb,heading,el("small",size(files.reduce((a,f)=>a+f.allocated_bytes,0))),toggle);panel.append(category);
            if(opened){
              const list=el("div","","emmc-files");
              files.forEach(f=>{
                const row=el("label","","emmc-file"),input=el("input");input.type="checkbox";input.checked=selected.has(f.path);input.disabled=!checked.can_delete||busy;
                input.onchange=()=>{if(input.checked)selected.add(f.path);else selected.delete(f.path);render();};
                row.append(input,el("span",f.path),el("small",size(f.allocated_bytes)));list.append(row);
              });panel.append(list);
            }
          }
        }else if(active==="expand"){
          const status={
            unconfirmed:label("Физический накопитель или таблица разделов не подтверждены.","Physical device or partition layout not verified."),
            partition_table_check_required:label("Есть свободная область рядом с разделом. Требуется проверка таблицы разделов перед расширением.","There is adjacent space. The partition table must be verified before expansion."),
            no_adjacent_space:label("Нет свободной области после раздела.","No free space immediately after the partition."),
            unsupported_or_readonly:label("Неподдерживаемая файловая система или режим только чтения.","Unsupported filesystem or read-only mode.")
          }[checked.expansion_status];
          const items=[[label("Физический объём","Physical capacity"),formatStorageBytes(checked.physical_bytes)],
            [label("Объём раздела","Partition size"),formatStorageBytes(checked.partition_bytes)],
            [label("Объём файловой системы","Filesystem capacity"),formatStorageBytes(checked.filesystem_bytes)],
            [label("Свободная область после раздела","Adjacent raw space"),formatStorageBytes(checked.adjacent_bytes)]];
          items.forEach(([name,value])=>panel.append(el("p",name+": "+value,"emmc-result")));
          if(status&&!["verified_plan","nothing_to_expand"].includes(checked.plan_status))panel.append(el("p",status,"emmc-result"));
          const planStatus={
            verified_plan:checked.can_expand?label("Расширение доступно после подтверждения резервной копии.","Expansion is available after confirming a backup."):label("План проверен. Разрешение на выполнение отсутствует.","Plan verified. Execution permission unavailable."),
            nothing_to_expand:label("Расширение не требуется.","No expansion needed."),
            maintenance_unavailable:label("Разрешение на проверку таблицы разделов не настроено.","Partition-table inspection permission is not configured."),
            printer_or_os_unknown:label("Подтвердите модель принтера и поддерживаемый Debian.","Confirm the printer model and supported Debian."),
            missing_growpart:label("Утилита growpart отсутствует.","growpart is not installed."),
            missing_resize2fs:label("Утилита resize2fs отсутствует.","resize2fs is not installed."),
            unsupported_or_unconfirmed:label("Безопасность расширения не подтверждена.","Expansion safety not verified.")
          }[checked.plan_status]||label("Проверка таблицы разделов не пройдена. Расширение заблокировано.","Partition-table verification did not pass. Expansion is blocked.");
          if(checked.plan){
            panel.append(el("p",label("Текущий объём ФС","Current filesystem size")+": "+formatStorageBytes(checked.plan.actual_filesystem_bytes),"emmc-result"));
            panel.append(el("p",label("Планируемый объём раздела","Planned partition size")+": "+formatStorageBytes(checked.plan.target_partition_bytes),"emmc-result"));
          }
          panel.append(el("p",planStatus,"emmc-result"));
        }else{
          const unknown=label("Нет данных","Unavailable"),notChecked=label("Не проверено","Not checked");
          const items=[
            [label("Производитель (ID)","Manufacturer ID"),checked.manufacturer_id||unknown],
            [label("Модель","Model"),checked.model||unknown],
            [label("Устройство","Device"),checked.device||unknown],
            [label("Раздел","Partition"),checked.partition||unknown],
            [label("Физический объём","Physical capacity"),formatStorageBytes(checked.physical_bytes)],
            [label("Объём раздела","Partition size"),formatStorageBytes(checked.partition_bytes)],
            [label("Файловая система","Filesystem"),checked.filesystem||unknown],
            [label("Состояние файловой системы","Filesystem health"),notChecked],
            [label("Износ памяти (код A / B)","Memory wear (A / B code)"),checked.wear_raw||unknown],
            [label("Резервные блоки (код pre-EOL)","Spare blocks (pre-EOL code)"),checked.pre_eol_raw||unknown],
            [label("Ошибки накопителя","Storage errors"),notChecked],
            [label("Режим записи","Access mode"),checked.read_only===true?label("Только чтение","Read-only"):checked.read_only===false?label("Чтение и запись","Read-write"):unknown]
          ];
          items.forEach(([name,value])=>panel.append(el("p",name+": "+value,"emmc-result")));
        }
      }
      for(const row of results){
        const ok=row.status==="deleted";
        panel.append(el("p",row.path+" · "+(ok?label("Удалён","Deleted"):label("Не удалён","Not deleted")),"emmc-result "+(ok?"emmc-ok":"emmc-error")));
      }
    }
    tabs.forEach(b=>b.onclick=()=>{active=b.dataset.emmcTab;checked=null;results=[];selected.clear();opened=false;feedback="";render();});
    new MutationObserver(render).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
    render();
    // One background synchronization on entering Manager, respecting its local mode.
    request("emmc-catalog-sync").catch(()=>{});
  })();
