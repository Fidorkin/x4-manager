;(() => {
  const panel=document.querySelector('[data-view="settings"]');
  if(!panel)return;
  const box=document.createElement("details");
  box.className="x4-components";
  panel.append(box);
  const el=(tag,text="")=>{const node=document.createElement(tag);node.textContent=text;return node};
  const label=(ru,en)=>document.documentElement.lang==="ru"?ru:en;
  const summary=el("summary"), description=el("p"), feedback=el("p"), actions=el("div"), list=el("div"), plan=el("div");
  feedback.setAttribute("role","status");
  box.append(summary,description,actions,feedback,list,plan);
  let busy=false;
  async function send(action,body={}){
    const headers={"X-X4-Action":"user-backup-"+action};
    if(action==="upload")headers["X-X4-Confirm"]="import-backup";
    const res=await fetch("/api/components",{method:"POST",headers,body:action==="upload"?body:JSON.stringify(body)});
    if(action==="download"&&res.ok&&res.headers.get("Content-Type")==="application/zip")return res.blob();
    const result=await res.json();
    if(res.status===403)throw Error(label("Откройте Manager с компьютера установки.","Use the computer that installed Manager."));
    if(result.error==="backup_plan_changed")throw Error(label("Архив или план изменился. Откройте план заново.","Archive or plan changed. Open the plan again."));
    if(!res.ok)throw Error(label("Операция отменена. Проверьте архив, доступность принтера, свободное место и незавершённые операции.","Operation cancelled. Check the archive, printer, free space and pending operations."));
    return result;
  }
  function button(text,callback){
    const node=el("button",text);node.type="button";node.onclick=()=>run(callback);return node;
  }
  async function run(callback){
    if(busy)return;
    busy=true;feedback.textContent="";
    box.setAttribute("aria-busy","true");
    for(const node of box.querySelectorAll("button,input"))node.disabled=true;
    try{await callback()}catch(error){feedback.textContent=error.message}
    finally{busy=false;box.removeAttribute("aria-busy");for(const node of box.querySelectorAll("button,input"))node.disabled=node.dataset.unavailable==="true";}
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
    summary.textContent=label("Резервные копии данных Manager","Manager data backups");
    description.textContent=label("Копии хранятся на принтере в backups/user/. Они не зашифрованы и не включают файлы Klipper или настройки браузера.","Copies are stored on the printer in backups/user/. They are not encrypted and exclude Klipper files and browser settings.");
    const file=el("input");file.type="file";file.accept=".zip";file.hidden=true;
    file.onchange=()=>{
      const archive=file.files[0];file.value="";
      if(!archive||!consent())return;
      run(async()=>{
        plan.replaceChildren();
        feedback.textContent=label("Загрузка и проверка…","Uploading and verifying…");
        const saved=await send("upload",archive);
        feedback.textContent=label("Копия сохранена. Данные не заменены.","Backup saved. No data replaced.");
        await refresh();await openPlan(saved.name);
      });
    };
    actions.replaceChildren(file,button(label("Загрузить ZIP с устройства","Upload ZIP from device"),()=>{file.disabled=false;file.click()}),button(label("Создать копию","Create backup"),async()=>{
      await send("create",{confirm:true});feedback.textContent=label("Копия создана и проверена.","Backup created and verified.");await refresh();
    }),button(label("Обновить список","Refresh list"),refresh));
  }
  async function refresh(){
    plan.replaceChildren();list.replaceChildren();
    const result=await send("list");
    if(!result.rows.length)list.append(el("p",label("Копий пока нет.","No backups yet.")));
    for(const row of result.rows){
      const section=el("section");
      section.append(el("p",new Date(row.modified*1000).toLocaleString()+" · "+(row.bytes/1024/1024).toFixed(2)+" MiB"),el("small",row.name),button(label("Скачать ZIP","Download ZIP"),()=>save(row.name)),button(label("Проверить и открыть план","Verify and open plan"),()=>openPlan(row.name)));
      list.append(section);
    }
    if(result.truncated)list.append(el("p",label("Показано 200 последних копий.","Showing the latest 200 backups.")));
  }
  async function openPlan(name){
    plan.replaceChildren();
    const result=await send("plan",{name});
    plan.append(el("h3",label("План восстановления","Restore plan")),el("p",name+" · "+result.archive_version+" → "+result.manager_version));
    plan.scrollIntoView({block:"start"});
    const checks=[];
    const statuses={
      ready:label("Совместимо","Compatible"),
      missing_component_or_data:label("Компонент или данные отсутствуют","Component or data missing"),
      incompatible_component_version:label("Другая версия компонента","Different component version"),
      incompatible_manager:label("Другая версия Manager","Different Manager version")
    };
    for(const row of result.groups){
      const line=el("label"), input=el("input");
      input.type="checkbox";input.value=row.source;
      input.dataset.unavailable=String(row.status!=="ready");input.disabled=row.status!=="ready";
      line.append(input,document.createTextNode((row.metadata.id||row.source)+" · "+(row.metadata.version||"")+" · "+row.files+" "+label("файл(ов)","file(s)")+" · "+(statuses[row.status]||row.status)));
      const item=el("p");item.append(line);plan.append(item);checks.push(input);
    }
    plan.append(el("p",label("Выберите группы. Текущие данные выбранных групп будут заменены; перед заменой создаётся отдельная проверенная копия.","Select groups. Current data in selected groups will be replaced; a separate verified backup is created first.")));
    plan.append(button(label("Восстановить выбранные","Restore selected"),async()=>{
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
  box.ontoggle=()=>{if(box.open)run(refresh);};
  new MutationObserver(()=>{titles();if(box.open&&!busy)run(refresh)}).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
})();
