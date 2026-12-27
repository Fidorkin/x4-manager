;(() => {
 const panel=document.querySelector('[data-update-tab-panel="settings"]')||document.querySelector('[data-view="settings"]');
 const node=(type,value="")=>{const el=document.createElement(type);el.textContent=value;return el};
 const box=node("details"),summary=node("summary"),controls=node("div"),status=node("p"),rows=node("div");
 box.className="x4-components";
 status.setAttribute("role","status");
 box.append(summary,controls,status,rows);
 panel.append(box);
 const tr=(ru,en)=>document.documentElement.lang==="ru"?ru:en;
 let busy=false,progress=null,currentStage="";
 let mode=null;
 let catalog=null;
 let selectedExtension="";
 let needsRefresh=false;
 let modeSaved=false;
 let error=null;
 const refreshErrors=new Set(["selection_changed","catalog_changed","catalog_unavailable","invalid_catalog","invalid_destination",
   "invalid_size","server_disabled","updates_disabled","developer_access_required"]);
 const stageText={check:["Проверка каталога и версии…","Checking catalog and version…"],download:["Скачивание ZIP…","Downloading ZIP…"],verify:["Проверка ZIP…","Verifying ZIP…"],unpack:["Распаковка ZIP…","Unpacking ZIP…"],backup:["Резервирование данных и расширения…","Backing up data and extension…"],configure:["Установка расширения…","Installing extension…"]};
 function stage(id){const pair=stageText[id];if(!pair)return;currentStage=tr(...pair);progress?.set(currentStage);if(!progress)status.textContent=currentStage;}
 async function call(action,data={}){
   let response;
   try{
     response=await fetch("/api/components",{method:"POST",headers:{"X-X4-Action":action,"Content-Type":"application/json","Accept":action==="release-apply"?"application/x-ndjson":"application/json"},body:JSON.stringify(data)});
   }catch{
     throw Error("manager_unreachable");
   }
   let result;
   try{result=action==="release-apply"&&typeof x4ReadProgress==="function"?await x4ReadProgress(response,stage):await response.json()}
   catch{throw Error("invalid_response")}
   if(!response.ok||result?.error||result?.ok===false)throw Error(result?.error||"invalid_response");
   return result;
 }
 async function run(work,button=null,initial=tr("Проверка…","Checking…")){
   if(busy)return;
   busy=true;
   currentStage=initial;progress=button&&typeof x4BeginOperation==="function"?x4BeginOperation(button,initial,tr("Выполняется…","Working…")):null;
   error=null;
   modeSaved=false;
   render();
   try{await work()}
   catch(e){
     error=e.message;
     if(refreshErrors.has(error))needsRefresh=true;
   }
   finally{progress?.finish();progress=null;busy=false;render()}
 }
 function render(){
   summary.textContent=tr("Режим работы","Operation mode");
   if(!box.open)return;
   controls.inert=rows.inert=busy;
   if(busy){
     status.textContent=progress?"":currentStage;return;
   }else if(error){
     const errors={
       manager_unreachable:tr("Не удалось связаться с менеджером.","Could not reach Manager."),
       catalog_unavailable:tr("Сервер каталога сейчас недоступен. Повторите проверку позже.","The catalog server is unavailable. Try checking again later."),
       invalid_response:tr("Менеджер вернул неожиданный ответ.","Manager returned an unexpected response."),
       invalid_component:tr("Каталог версий несовместим с этой сборкой.","The version catalog is incompatible with this build."),
       invalid_catalog:tr("Сервер вернул некорректный каталог выпусков.","The server returned an invalid release catalog."),
       invalid_destination:tr("Адрес архива в каталоге не поддерживается.","The archive URL in the catalog is unsupported."),
       invalid_size:tr("Размер архива не соответствует каталогу или превышает ограничение.","The archive size does not match the catalog or exceeds the limit."),
       server_disabled:tr("Включите подключение к серверу в настройках.","Enable server access in settings."),
       updates_disabled:tr("Выдача обновлений отключена.","Updates disabled by server."),
       developer_access_required:tr("На принтере нет действующего ключа разработчика.","A valid developer key is required on the printer."),
       installation_client_only:tr("Откройте настройки с компьютера установки.","Use the computer that installed Manager."),
       catalog_changed:tr("Версия или каталог изменились. Обновите список.","Version or catalog changed. Refresh the list."),
       selection_changed:tr("Файлы расширения изменились. Проверьте версии перед повторной попыткой.","Extension files changed. Check versions before retrying."),
       checksum_mismatch:tr("Контрольная сумма ZIP не совпала. Установка отменена.","ZIP checksum mismatch. Installation cancelled."),
       printer_or_component_unavailable:tr("Проверьте состояние печати и доступность Moonraker.","Check the print state and Moonraker connection.")
     };
     status.textContent=errors[error]||tr("Операция не выполнена. ","Operation failed. ")+error;
     if(catalog&&needsRefresh){
       status.textContent+=" "+tr("Показан предыдущий список.","Showing the previous list.");
     }
   }else if(modeSaved){
     status.textContent=tr("Режим сохранён.","Mode saved.");
   }else if(catalog&&needsRefresh){
     status.textContent=tr("Показан предыдущий список. Проверьте версии перед установкой.","Showing the previous list. Check versions before installing.");
   }else{
     status.textContent=catalog&&!catalog.data.items.length
       ? tr("Других версий для установленных расширений нет.","No alternative versions for installed extensions.") : "";
   }
   if(mode===null){
     if(error){
       const retry=node("button",tr("Повторить загрузку","Retry loading"));
       retry.type="button";
       retry.onclick=()=>loadMode(retry);
       controls.replaceChildren(retry);
     }else{
       controls.replaceChildren();
     }
     return;
   }
   const select=node("select");
   select.setAttribute("aria-label",tr("Режим работы","Mode"));
   const modes=[["standard",tr("Обычный","Standard")],["tester",tr("Тестировщик","Tester")],["developer",tr("Разработчик","Developer")]];
   for(const [id,title] of modes)select.add(new Option(title,id,false,id===mode));
   select.onchange=()=>{
     const selected=select.value;
     run(async()=>{
       const result=await call("release-mode",{mode:selected,confirm:true});
       if(result.mode!==mode)catalog=null;
       mode=result.mode;
       modeSaved=true;
     });
   };
   const load=node("button",tr("Другие версии расширений","Other extension versions"));
   load.onclick=()=>run(async()=>{
     needsRefresh=true;
     const result=await call("release-list");
     mode=result.mode;
     catalog={data:{...result,items:result.items.filter(item=>item.version!==item.installed&&item.status!=="current")},checkedAt:new Date()};
     needsRefresh=false;
   },load,tr("Загрузка каталога версий…","Loading release catalog…"));
   controls.replaceChildren(select,load);
   rows.replaceChildren();
   if(!catalog)return;
   const {data,checkedAt}=catalog;
   const displayedTime=new Intl.DateTimeFormat(document.documentElement.lang||undefined,{
     dateStyle:"medium",timeStyle:"short"
   }).format(checkedAt);
   const time=node("time",displayedTime);
   time.dateTime=checkedAt.toISOString();
   const checked=node("p",tr("Последняя успешная проверка — ","Last successful check — "));
   checked.append(time);
   rows.append(checked);
   const extensionIds=[...new Set(data.items.map(item=>item.id))].sort();
   if(!extensionIds.includes(selectedExtension))selectedExtension="";
   const versionRows=[];
   if(extensionIds.length>1){
     const label=node("label",tr("Расширение ","Extension "));
     const filter=node("select");
     filter.add(new Option(tr("Все расширения","All extensions"),""));
     for(const id of extensionIds)filter.add(new Option(id,id));
     filter.value=selectedExtension;
     filter.onchange=()=>{
       selectedExtension=filter.value;
       for(const entry of versionRows){
         entry.row.hidden=Boolean(selectedExtension&&entry.id!==selectedExtension);
       }
     };
     label.append(filter);
     rows.append(label);
   }
   const names={current:tr("Актуальная","Current"),archived:tr("Архивная","Archived"),test:tr("Тестовая","Test"),development:tr("В разработке","In development")};
   for(const item of data.items){
     const row=node("div"),title=item.id+" · "+item.version;
     row.append(node("strong",title),node("small",(names[item.status]||item.status)+" · "+tr("Установлена ","Installed ")+item.installed));
     if(item.path)row.append(node("small",item.path));
     if(item.version!==item.installed){
       const apply=node("button",item.status==="archived"?tr("Вернуться к версии","Roll back"):tr("Установить","Install"));
       apply.disabled=needsRefresh;
       apply.onclick=()=>{
         if(busy||needsRefresh)return;
         if(!confirm(item.id+" · "+item.installed+" → "+item.version+(item.path?"\n"+item.path:"")+"?"))return;
         run(async()=>{
           await call("release-apply",{id:item.id,version:item.version,installed:item.installed,path:item.path,mode:data.mode,revision:data.revision,sha256:item.sha256,confirm:true});
           location.reload();
         },apply,tr("Проверка каталога и версии…","Checking catalog and version…"));
       };
       row.append(apply);
     }
     row.hidden=Boolean(selectedExtension&&item.id!==selectedExtension);
     versionRows.push({id:item.id,row});
     rows.append(row);
   }
 }
 function loadMode(button=null){
   return run(async()=>{
     const state=await call("release-mode-status");
     if(mode!==state.mode)catalog=null;
     mode=state.mode;
   },button,tr("Чтение режима работы…","Reading operation mode…"));
 }
 render();
 box.ontoggle=()=>{
   if(box.open)loadMode();
 };
 new MutationObserver(render).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
})();
