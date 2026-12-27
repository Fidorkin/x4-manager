;(() => {
  const panel=document.querySelector('[data-update-tab-panel="backups"]')||document.querySelector('[data-view="settings"]');
  if(!panel)return;
  const box=document.createElement("details");
  box.className="x4-components x4-user-backups";
  panel.append(box);
  const el=(tag,text="")=>{const node=document.createElement(tag);node.textContent=text;return node};
  const label=(ru,en)=>document.documentElement.lang==="ru"?ru:en;
  const summary=el("summary"), description=el("p"), feedback=el("p"), actions=el("div"), list=el("div"), plan=el("div");
  feedback.setAttribute("role","status");
  box.append(summary,description,actions,feedback,list,plan);
  actions.className="x4-backup-actions";
  list.className="x4-backup-list";
  plan.className="x4-backup-plan";
  let busy=false, languageChanged=false,progress=null;
  const local=(node,ru,en)=>{node.dataset.ru=ru;node.dataset.en=en;node.textContent=label(ru,en);return node;};
  const text=(tag,ru,en)=>local(el(tag),ru,en);
  const control=(ru,en,callback)=>local(button("",callback),ru,en);
  function translate(){
    for(const node of box.querySelectorAll("[data-ru][data-en]"))node.textContent=label(node.dataset.ru,node.dataset.en);
  }
  function disabled(state){
    for(const node of box.querySelectorAll("button,input"))node.disabled=state||node.dataset.unavailable==="true";
  }
  async function send(action,body={}){
    const stages={list:["Чтение списка копий…","Reading backup list…"],download:["Скачивание ZIP…","Downloading ZIP…"],upload:["Загрузка и проверка ZIP…","Uploading and verifying ZIP…"],create:["Создание и проверка копии…","Creating and verifying backup…"],plan:["Проверка архива и плана…","Verifying archive and plan…"],restore:["Резервирование и восстановление данных…","Backing up and restoring data…"]};
    const stage=stages[action]?label(...stages[action]):null;
    if(stage){progress?.set(stage);if(!progress)feedback.textContent=stage;}

    const headers={"X-X4-Action":"user-backup-"+action};
    if(action==="upload")headers["X-X4-Confirm"]="import-backup";
    let res;
    try{res=await fetch("/api/components",{method:"POST",headers,body:action==="upload"?body:JSON.stringify(body)});}
    catch{throw Error(label("Связь с Manager прервана. Обновите список перед повторной попыткой.","Connection to Manager lost. Refresh the list before trying again."));}
    if(action==="download"&&res.ok&&res.headers.get("Content-Type")==="application/zip")return res.blob();
    let result;
    try{result=await res.json();}catch{throw Error(label("Не удалось прочитать ответ Manager. Обновите список.","Could not read the Manager response. Refresh the list."));}
    if(res.status===403)throw Error(label("Откройте Manager с компьютера установки.","Use the computer that installed Manager."));
    if(result.error==="backup_plan_changed")throw Error(label("Архив или план изменился. Откройте план заново.","Archive or plan changed. Open the plan again."));
    if(!res.ok)throw Error(label("Операция отменена. Проверьте архив, доступность принтера, свободное место и незавершённые операции.","Operation cancelled. Check the archive, printer, free space and pending operations."));
    if(!progress&&feedback.textContent===stage)feedback.textContent="";
    return result;
  }
  function button(text,callback){
    const node=el("button",text);node.type="button";node.onclick=()=>run(callback,node);return node;
  }
  async function run(callback,button=null){
    if(busy)return;
    busy=true;feedback.textContent="";
    progress=button&&typeof x4BeginOperation==="function"?x4BeginOperation(button,label("Подготовка…","Preparing…"),label("Выполняется…","Working…")):null;
    box.setAttribute("aria-busy","true");
    disabled(true);
    try{await callback()}catch(error){feedback.textContent=error.message}
    finally{progress?.finish();progress=null;busy=false;box.removeAttribute("aria-busy");disabled(false);if(languageChanged){languageChanged=false;translate();}}
  }
  function consent(){
    return confirm(label("ZIP может содержать личные данные. Передавайте его только по доверенной сети. Архив и HTTP-соединение не зашифрованы. Продолжить?","ZIP may contain private data. Use a trusted network. Neither the archive nor HTTP is encrypted. Continue?"));
  }
  async function save(name){
    if(!consent())return;
    const blob=await send("download",{name,confirm:true});
    const link=el("a");
    link.href=URL.createObjectURL(blob);link.download=name;
    document.body.append(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(link.href),60000);
  }
  function titles(){
    local(summary,"Резервные копии данных Manager","Manager data backups");
    local(description,"Копии хранятся на принтере в backups/user/. Они не зашифрованы и не включают файлы Klipper или настройки браузера.","Copies are stored on the printer in backups/user/. They are not encrypted and exclude Klipper files and browser settings.");
    const file=el("input");file.type="file";file.accept=".zip";file.hidden=true;
    file.onchange=()=>{
      const archive=file.files[0];file.value="";
      if(!archive||!consent())return;
      return run(async()=>{
        plan.replaceChildren();
        feedback.textContent=label("Загрузка и проверка…","Uploading and verifying…");
        const saved=await send("upload",archive);
        feedback.textContent=label("Копия сохранена. Данные не заменены.","Backup saved. No data replaced.");
        await refresh();await openPlan(saved.name);
      },upload);
    };
    const upload=control("Загрузить ZIP с устройства","Upload ZIP from device",()=>{});
    upload.onclick=()=>{if(!busy)file.click();};
    actions.replaceChildren(file,upload,control("Создать копию","Create backup",async()=>{
      await send("create",{confirm:true});feedback.textContent=label("Копия создана и проверена.","Backup created and verified.");await refresh();
    }),control("Обновить список","Refresh list",refresh));
  }
  async function refresh(){
    plan.replaceChildren();list.replaceChildren();
    const result=await send("list");
    if(!result.rows.length)list.append(text("p","Копий пока нет.","No backups yet."));
    for(const row of result.rows){
      const section=el("section");
      section.append(el("p",new Date(row.modified*1000).toLocaleString()+" · "+(row.bytes/1024/1024).toFixed(2)+" MiB"),el("small",row.name),control("Скачать ZIP","Download ZIP",()=>save(row.name)),control("Проверить и открыть план","Verify and open plan",()=>openPlan(row.name)));
      list.append(section);
    }
    if(result.truncated)list.append(text("p","Показано 200 последних копий.","Showing the latest 200 backups."));
  }
  async function openPlan(name){
    plan.replaceChildren();
    const result=await send("plan",{name});
    plan.append(text("h3","План восстановления","Restore plan"),el("p",name+" · "+result.archive_version+" → "+result.manager_version));
    plan.scrollIntoView({block:"start"});
    const checks=[];
    const statuses={
      ready:["Совместимо","Compatible"],
      missing_component_or_data:["Компонент или данные отсутствуют","Component or data missing"],
      incompatible_component_version:["Другая версия компонента","Different component version"],
      incompatible_manager:["Другая версия Manager","Different Manager version"]
    };
    for(const row of result.groups){
      const line=el("label"), input=el("input");
      input.type="checkbox";input.value=row.source;
      input.dataset.unavailable=String(row.status!=="ready");input.disabled=row.status!=="ready";
      const prefix=(row.metadata.id||row.source)+" · "+(row.metadata.version||"")+" · "+row.files+" ";
      const status=statuses[row.status]||[row.status,row.status];
      line.append(input,text("span",prefix+"файл(ов) · "+status[0],prefix+"file(s) · "+status[1]));
      const item=el("p");item.append(line);plan.append(item);checks.push(input);
    }
    plan.append(text("p","Выберите группы. Текущие данные выбранных групп будут заменены; перед заменой создаётся отдельная проверенная копия.","Select groups. Current data in selected groups will be replaced; a separate verified backup is created first."));
    plan.append(control("Восстановить выбранные","Restore selected",async()=>{
      const groups=checks.filter(i=>i.checked&&i.dataset.unavailable!=="true").map(i=>i.value);
      if(!groups.length)throw Error(label("Выберите совместимые группы.","Select compatible groups."));
      if(!confirm(label("Заменить данные выбранных групп?","Replace data in the selected groups?")))return;
      try{
        const done=await send("restore",{name,groups,token:result.token,confirm:true});
        feedback.textContent=label("Восстановлено групп: ","Groups restored: ")+done.restored+" · "+done.safety_backup;
        if(done.retained_transaction)feedback.textContent+=" · "+label("Сохранена папка транзакции.","Transaction folder retained.");
        await refresh();
      }catch(error){plan.replaceChildren();throw error}
    }));
  }
  titles();
  box.ontoggle=()=>{if(box.open)return run(refresh);};
  new MutationObserver(()=>{if(busy)languageChanged=true;translate();}).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
})();
