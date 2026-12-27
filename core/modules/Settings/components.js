;(() => {
  const panel=document.querySelector('[data-update-tab-panel="modules"]')||document.querySelector('[data-view="settings"]');
  const trashPanel=document.querySelector('[data-update-tab-panel="trash"]');
  const box=document.createElement("details");
  box.className="x4-components";
  panel.append(box);
  const el=(tag,text)=>{const a=document.createElement(tag);a.textContent=text;return a};
  const label=(ru,en)=>document.documentElement.lang==="ru"?ru:en;
  const summary=el("summary","");
  const feedback=el("p","");
  feedback.setAttribute("role","status");
  const content=el("div","");
  box.append(summary,feedback,content);
  const trashBox=trashPanel?el("details",""):null,trashContent=trashBox?el("div",""):content,trashFeedback=trashBox?el("p",""):feedback;
  if(trashBox){
    trashBox.className="x4-components";trashFeedback.setAttribute("role","status");
    trashBox.append(el("summary",""),trashFeedback,trashContent);trashPanel.append(trashBox);
  }
  const title=()=>summary.textContent=label("Модули и расширения","Modules and extensions");
  title();
  const hex=s=>Array.from(new TextEncoder().encode(s),x=>x.toString(16).padStart(2,"0")).join("");
  const dependencyLabels=/*dependency-labels*/null;
  const messages=()=>dependencyLabels[document.documentElement.lang]||dependencyLabels.en;
  function warnings(affected){
    const t=messages();
    const lines=[];
    for(const inside of [true,false]){
      const group=affected.filter(item=>item.inside===inside);
      if(group.length)lines.push(inside?t.moduleImpact:t.dependencyImpact,...group.map(x=>"• "+x.path));
    }
    return lines.join("\n");
  }
  async function send(action,path="",file,destination,impact,destinationId,sourceId){
    const headers={"X-X4-Action":action};
    if(action==="data-import")headers["X-X4-Confirm"]="replace-data";
    if(file){
      headers["X-X4-Module"]=hex(path);
      if(destinationId)headers["X-X4-Destination-Id"]=destinationId;
    }
    const res=await fetch("/api/components",{method:"POST",headers,body:file || JSON.stringify({path,destination,confirm:true,impact,destinationId,sourceId})});
    if(res.status===409 && (await res.clone().json()).error==="selection_changed")
      throw Object.assign(Error(messages().selectionChanged),{code:"selection_changed"});
    if(res.status===409 && (await res.clone().json()).error==="impact_changed")throw Error(messages().impactChanged);
    if(res.status===409 && (await res.clone().json()).error==="name_occupied")
      throw Error(label("Имя папки или ID уже заняты. Проверьте также отключённые компоненты и корзину.","Folder name or ID already in use. Check disabled components and trash too."));
    if((action==="data-import"||action==="data-undo")&&res.status===400)throw Error(label("Нужен архив данных того же расширения и той же версии.","Choose a data archive from this extension and version."));
    if(action==="data-export"&&res.status===400)throw Error(label("Нет данных для переноса или превышены ограничения архива.","No transferable data or archive limits exceeded."));
    if(action==="restore"&&res.status===400)throw Error(label("Исходный модуль недоступен или повреждены файлы. Попробуйте выбрать другой модуль.","Original module unavailable or files damaged. Try another module."));
    if(action==="factory"&&res.status===400)throw Error(label("Проверьте тип ZIP и версию комплекта. Изменённые и сторонние архивы нельзя установить как штатные.","Check archive type and kit version. Modified and third-party packages are not factory components."));
    if(!res.ok)throw Error(res.status===403?label("Доступ с компьютера, с которого установлен менеджер.","Use the computer that installed Manager."):label("Действие отменено. Проверьте состояние печати, доступность Moonraker и файлы расширения.","Action cancelled. Check printer status, Moonraker and extension files."));
    return res;
  }
  function reloadPanel(){
    try{sessionStorage.setItem("x4-open-components","1")}catch{}
    location.reload();
  }
  let renderGeneration=0;
  async function render(){
    const generation=++renderGeneration;
    title();
    if(!box.open&&!trashBox?.open)return;
    content.replaceChildren();
    trashContent.replaceChildren();
    feedback.textContent=trashFeedback.textContent="";
    try{
      feedback.textContent=trashFeedback.textContent=label("Загрузка списка компонентов…","Loading components…");
      const {rows,factory,problems=[]}=await (await send("list")).json();
      if(generation!==renderGeneration||(!box.open&&!trashBox?.open))return;
      feedback.textContent=trashFeedback.textContent="";
      if(problems.length){
        const t=messages();
        const section=el("section","");
        section.className="x4-problems";
        section.append(el("h3",t.componentProblems+" ("+problems.length+")"));
        for(const issue of problems){
          const item=el("p","");
          item.append(el("code",issue.path),el("small",t[issue.reason]||t.badFolder));
          section.append(item);
        }
        const check=el("button",t.recheckFiles);
        check.type="button";
        check.onclick=reloadPanel;
        section.append(check);
        content.append(section);
      }
      const create=el("form","");
      create.className="x4-module-create";
      const field=el("input","");
      field.required=true;field.maxLength=63;
      field.placeholder=label("Название нового модуля","New module name");
      field.setAttribute("aria-label",field.placeholder);
      const submit=el("button",label("Создать модуль","Create module"));
      submit.type="submit";
      create.append(field,submit);
      content.append(create);
      create.onsubmit=async event=>{
        event.preventDefault();
        const title=field.value.trim();
        if(!/^[\p{L}\p{N}_][\p{L}\p{N}_ .()-]{0,62}$/u.test(title)||title.endsWith(".")){
          feedback.textContent=label("Введите название без слешей и точки в конце.","Enter a name without slashes or a trailing dot.");
          return;
        }
        const progress=typeof x4BeginOperation==="function"?x4BeginOperation(submit,label("Создание модуля…","Creating module…"),label("Выполняется…","Working…")):null;
        submit.disabled=true;
        try{await send("create-module",title);reloadPanel()}
        catch(err){feedback.textContent=err.message}
        finally{progress?.finish();submit.disabled=false}
      };
      function factoryButton(parent,destination,title,destinationId){
        const button=el("button",title);
        button.type="button";
        parent.append(button);
        button.onclick=()=>{
          const picker=el("input","");
          picker.type="file";picker.accept=".zip";
          picker.onchange=async()=>{
            const file=picker.files[0];
            if(!file||!confirm(title+" · "+file.name+" → "+destination+"?"))return;
            const progress=typeof x4BeginOperation==="function"?x4BeginOperation(button,label("Проверка и установка ZIP…","Verifying and installing ZIP…"),label("Выполняется…","Working…")):null;
        button.disabled=true;
            try{await send("factory",destination,file,undefined,undefined,destinationId);reloadPanel()}
            catch(err){
              if(err.code==="selection_changed")await render();
              feedback.textContent=err.message;
            }
            finally{progress?.finish();button.disabled=false}
          };
          picker.click();
        };
      }
      if(factory){
        factoryButton(content,"modules",label("Установить модуль из ZIP","Install module from ZIP"));
        content.append(el("p",label("Выбирайте архивы из комплекта этой версии. Сначала установите модуль, затем добавьте расширения в нужный раздел.","Use archives from this kit. Install a module first, then add extensions to the desired section.")));
      }
      const modules=rows.filter(x=>x.kind==="module"&&!x.disabled);
      if(trashBox&&!rows.some(row=>row.kind==="trash"))trashContent.append(el("p",label("Корзина пуста.","Trash is empty.")));
      for(const row of rows){
        const group=el("div","");
        group.append(el("strong",row.kind==="trash"?row.id:row.path));
        if(row.kind==="trash")group.append(el("small",label("В корзине до ","In trash until ")+new Date(row.expires*1000).toLocaleString()));
        else group.append(el("small",row.id));
        if(row.pinned)group.append(el("small",label("Закреплено","Pinned")));
        if(row.parentUnavailable)group.append(el("small",messages().parentUnavailable));
        if(row.missing?.length)group.append(el("small",messages().missingDependencies+" · "+row.missing.map(id=>rows.find(x=>x.kind!=="trash"&&x.id===id)?.path||id).join(", ")));
        const conflicts=rows.filter(x=>x.kind===row.kind&&x.kind!=="trash"&&x.id===row.id&&x.path!==row.path);
        if(conflicts.length){
          group.append(el("p",label("Тот же ID у ","Same ID as ")+conflicts.map(x=>x.path).join(", ")));
          const translations=messages();
          const activeCopy=[row,...conflicts].find(candidate=>candidate.active);
          group.append(el("small",activeCopy
            ? translations.duplicateActive+" · "+activeCopy.path
            : translations.duplicateNoActive));
          group.append(el("small",label("Выберите копию, которой нужен новый ID. Данные и переводы сохранятся. Дубликаты расширений станут локальными без системных действий.","Choose the copy that needs a new ID. Data and translations stay intact. Duplicate extensions become local copies without system actions.")));
        }
        const actions=el("div","");
        group.append(actions);
        (row.kind==="trash"?trashContent:content).append(group);
        const add=(action,ru,en,select)=>{
          const btn=el("button",label(ru,en));
          btn.type="button";
          actions.append(btn);
          async function run(file){
            const prompt=action==="data-undo"?label("Восстановить предыдущее содержимое папки данных, даже если она была пустой","Restore the previous data folder, even if it was empty"):action==="data-import"?label("Заменить все данные расширения из выбранного архива","Replace all extension data from this archive"):action==="data-export"?label("Скачать личные данные расширения, которые могут содержать пароли","Download private extension data that may include passwords"):btn.textContent;
            const progress=typeof x4BeginOperation==="function"?x4BeginOperation(btn,label("Проверка операции…","Checking operation…"),label("Выполняется…","Working…")):null;
            btn.disabled=true;
            try{
              const check=["disable","trash","purge"].includes(action)?await (await send("impact",row.path)).json():null;
              const warning=check?warnings(check.affected):"";
              const question=prompt+" — "+(row.kind==="trash"?row.id:row.path)+(file?" · "+file.name:"")+(select?" · "+select.selectedOptions[0].textContent:"")+"?";
              const details=[question,warning];
              if(action==="detach"||action==="detach-module"){
                const t=messages();
                details.push(t.copyCurrentId+" · "+row.id);
                if(row.active)details.push(t.copyActiveWarning);
                details.push(action==="detach-module"?t.copyModuleEffect:t.copyExtensionEffect);
              }
              if(action!=="export"&&!confirm(details.filter(Boolean).join("\n\n")))return;
              const destination=select?.value||undefined;
              const targetId=action==="restore"?modules.find(m=>m.path===destination)?.id:undefined;
              progress?.set(label("Выполнение: ","Running: ")+prompt);
              const response=await send(action,row.path,file,destination,check?.token,targetId);
              if(action==="export"||action==="data-export"){
                const a=el("a","");
                a.download=row.id+(action==="data-export"?".data.zip":".zip");
                a.href=URL.createObjectURL(await response.blob());
                a.click();
                setTimeout(()=>URL.revokeObjectURL(a.href),1000);
              }else reloadPanel();
            }catch(err){(row.kind==="trash"?trashFeedback:feedback).textContent=err.message}
            finally{progress?.finish();btn.disabled=false}
          }
          btn.onclick=()=>{
            if(action!=="install"&&action!=="data-import")return run();
            const file=el("input","");
            file.type="file";
            file.accept=".zip";
            file.onchange=()=>{if(file.files[0])run(file.files[0])};
            file.click();
          };
          return btn;
        };
        if(row.kind==="trash"){
          const choose=el("select","");
          choose.setAttribute("aria-label",label("Куда восстановить ","Restore destination for ")+row.id);
          const t=messages();
          const original=row.originalModule&&!row.originalOccupied;
          if(!original)group.append(el("small",row.originalOccupied?t.restoreOccupied:t.restoreUnavailable));
          if(original||row.restoreTargets?.length){
            choose.add(new Option(original?t.restoreOriginal+" · "+row.originalModule:t.restoreChoose,""));
            for(const path of row.restoreTargets||[])choose.add(new Option(path,path));
            actions.append(choose);
            const restore=add("restore",t.restoreAction,t.restoreAction,choose);
            const sync=()=>restore.disabled=!original&&!choose.value;
            choose.onchange=sync;
            sync();
          }else group.append(el("small",t.restoreNoTarget));
          add("discard","Удалить из корзины навсегда","Delete permanently from trash");
          continue;
        }
        if(row.disabled)add("enable","Включить","Enable");
        else add("disable","Отключить","Disable");
        if(row.kind==="module"){
          if(conflicts.length)add("detach-module","Сделать модуль независимой копией","Make module independent");
          if(factory&&row.active)factoryButton(actions,row.path,label("Установить расширение из ZIP","Install extension from ZIP"),row.id);
          if(!row.disabled)add("install","Импорт ZIP как копии","Import ZIP as copy");continue}
        const targets=modules.filter(x=>row.moveTargets?.includes(x.path));
        if(targets.length){
          const choose=el("select","");
          choose.setAttribute("aria-label",label("Куда перенести ","Move destination for ")+row.path);
          for(const target of targets)choose.add(new Option(target.path,target.path));
          const move=el("button",label("Перенести","Move"));
          move.type="button";
          move.onclick=async()=>{
            if(!confirm(row.path+" → "+choose.value+"?"))return;
            const progress=typeof x4BeginOperation==="function"?x4BeginOperation(move,label("Перенос расширения…","Moving extension…"),label("Выполняется…","Working…")):null;
        move.disabled=true;
            try{await send("move",row.path,null,choose.value,undefined,targets.find(m=>m.path===choose.value)?.id,row.id);reloadPanel()}
            catch(err){feedback.textContent=err.message}
            finally{progress?.finish();move.disabled=false}
          };
          actions.append(choose,move);
        }
        if(row.skippedBackups)actions.append(el("small",label("Пропущено копий расширения, не прошедших проверку — ","Extension backups skipped after failed checks — ")+row.skippedBackups));
        if(row.backups?.length&&!row.disabled&&!conflicts.length){
          const choose=el("select","");
          choose.setAttribute("aria-label",label("Резервная копия ","Backup for ")+row.path);
          for(const b of row.backups)choose.add(new Option(b.version+" · "+new Date(b.created).toLocaleString(),b.file));
          actions.append(el("small",label("При откате сохранятся текущие данные и ваши правки переводов.","Rollback keeps your current data and translation edits.")),choose);
          add("rollback","Откатить расширение","Roll back extension",choose);
        }
        add("export","Экспорт ZIP","Export ZIP");
        if(!conflicts.length){
          add("data-export","Экспорт данных","Export data");
          add("data-import","Импорт данных","Import data");
          if(row.previousDataState==="invalid")actions.append(el("small",label("Копия данных повреждена или недоступна. Текущие данные сохранены.","Data backup is damaged or unavailable. Current data is unchanged.")));
          if(row.previousDataState==="incompatible")actions.append(el("small",label("Копия данных относится к другой версии расширения.","Data backup belongs to a different extension version.")));
          if(row.previousDataState==="empty")add("data-undo","Вернуть пустую папку данных","Restore empty data folder");
          else if(row.previousData)add("data-undo","Заменить данные предыдущей копией","Replace data with previous copy");
        }
        if(conflicts.length)add("detach","Сделать независимой копией","Make independent");
        add("trash","В корзину","Move to trash");
        add("purge","Удалить навсегда","Delete permanently");
      }
    }catch(err){
      if(generation===renderGeneration&&(box.open||trashBox?.open))feedback.textContent=trashFeedback.textContent=err.message;
    }
  }
  box.ontoggle=()=>{if(box.open)render()};
  if(trashBox)trashBox.ontoggle=()=>{if(trashBox.open)render()};
  try{
    if(sessionStorage.getItem("x4-open-components")==="1"){
      sessionStorage.removeItem("x4-open-components");
      if(!trashPanel){box.open=true;requestAnimationFrame(()=>box.scrollIntoView({block:"start"}));}
    }
  }catch{}
  new MutationObserver(render).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
})();
