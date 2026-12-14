;(() => {
 const panel=document.querySelector('[data-view="settings"]');
 const node=(type,value="")=>{const el=document.createElement(type);el.textContent=value;return el};
 const box=node("details"),summary=node("summary"),controls=node("div"),status=node("p"),rows=node("div");
 box.className="x4-components";
 status.setAttribute("role","status");
 box.append(summary,controls,status,rows);
 panel.append(box);
 const tr=(ru,en)=>document.documentElement.lang==="ru"?ru:en;
 let busy=false;
 async function call(action,data={}){
   const response=await fetch("/api/components",{method:"POST",headers:{"X-X4-Action":action,"Content-Type":"application/json"},body:JSON.stringify(data)});
   const result=await response.json();
   if(!response.ok)throw Error(result.error);
   return result;
 }
 async function run(work){
   if(busy)return;
   busy=true;
   controls.inert=rows.inert=true;
   status.textContent=tr("Проверка…","Checking…");
   try{await work()}
   catch(e){
     const errors={
       server_disabled:tr("Включите подключение к серверу в настройках.","Enable server access in settings."),
       updates_disabled:tr("Выдача обновлений отключена.","Updates disabled by server."),
       developer_access_required:tr("На принтере нет действующего ключа разработчика.","A valid developer key is required on the printer."),
       installation_client_only:tr("Откройте настройки с компьютера установки.","Use the computer that installed Manager."),
       catalog_changed:tr("Версия или каталог изменились. Обновите список.","Version or catalog changed. Refresh the list."),
       checksum_mismatch:tr("Контрольная сумма ZIP не совпала. Установка отменена.","ZIP checksum mismatch. Installation cancelled."),
       printer_or_component_unavailable:tr("Проверьте состояние печати и доступность Moonraker.","Check the print state and Moonraker connection.")
     };
     status.textContent=errors[e.message]||tr("Операция не выполнена. ","Operation failed. ")+e.message;
   }finally{busy=false;controls.inert=rows.inert=false}
 }
 function render(){
   summary.textContent=tr("Режим работы и версии расширений","Mode and extension versions");
   if(!box.open)return;
   run(async()=>{
     const state=await call("list");
     const select=node("select");
     select.setAttribute("aria-label",tr("Режим работы","Mode"));
     for(const [id,title] of [["standard",tr("Обычный","Standard")],["tester",tr("Тестировщик","Tester")],["developer",tr("Разработчик","Developer")]]){
       select.add(new Option(title,id,false,id===state.mode));
     }
     select.onchange=()=>run(async()=>{
       rows.replaceChildren();
       try{
         const result=await call("release-mode",{mode:select.value,confirm:true});
         state.mode=result.mode;
         status.textContent=tr("Режим сохранён.","Mode saved.");
       }finally{select.value=state.mode}
     });
     const load=node("button",tr("Проверить версии","Check versions"));
     controls.replaceChildren(select,load);
     rows.replaceChildren();
     status.textContent="";
     load.onclick=()=>run(async()=>{
       rows.replaceChildren();
       const data=await call("release-list");
       const names={current:tr("Актуальная","Current"),archived:tr("Архивная","Archived"),test:tr("Тестовая","Test"),development:tr("В разработке","In development")};
       status.textContent=data.items.length?"":tr("Для установленных расширений пока нет выпусков.","No releases for installed extensions yet.");
       for(const item of data.items){
         const row=node("div"),title=item.id+" · "+item.version;
         row.append(node("strong",title),node("small",names[item.status]+" · "+tr("Установлена ","Installed ")+item.installed));
         if(item.version!==item.installed){
           const apply=node("button",item.status==="archived"?tr("Вернуться к версии","Roll back"):tr("Установить","Install"));
           apply.onclick=()=>{
             if(!confirm(item.id+" · "+item.installed+" → "+item.version+"?"))return;
             run(async()=>{
               await call("release-apply",{id:item.id,version:item.version,installed:item.installed,mode:data.mode,revision:data.revision,sha256:item.sha256,confirm:true});
               location.reload();
             });
           };
           row.append(apply);
         }
         rows.append(row);
       }
     });
   });
 }
 render();
 box.ontoggle=render;
 new MutationObserver(render).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
})();
