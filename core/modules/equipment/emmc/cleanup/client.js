    async function remove(){
      if(busy||!checked?.can_delete||!selected.size)return;
      if(!await confirmAction(label("Удалить выбранные файлы безвозвратно?","Permanently delete selected files?")))return;
      const selection=Object.fromEntries(checked.files.filter(x=>selected.has(x.path)).map(x=>[x.path,x.identity]));
      busy=true;stage="remove";results=[];render();
      const task=typeof x4StartProgress==="function"?x4StartProgress():null;
      try{
        const answer=await request("emmc-delete",{confirm:true,revision:checked.revision,selection});
        results=answer.results;
        task?.step();stage="verify";render();
        checked=await request("emmc-check");saveCheck(checked);
        if(typeof refreshSystem==="function")refreshSystem();
      }catch{checked=null;warning(label("Удаление не подтверждено. Проверьте состояние повторно.","Deletion not confirmed. Check status again."));}
      finally{selected.clear();opened=false;categoryEnabled=false;task?.finish();busy=false;render();}
    }

    async function setCachePrevention(enabled){
      if(busy||!checked?.can_change_cache_policy)return;
      if(!await confirmAction(enabled?label("Отключить создание двух бинарных индексов APT? Это не отключит обновления списков пакетов и не удалит существующие файлы.","Disable creation of the two APT binary indexes? This will not disable package-list updates or delete existing files."):label("Удалить только настройку X4 Manager и вернуть стандартное поведение APT?","Remove only the X4 Manager setting and restore standard APT behavior?")))return;
      busy=true;stage="check";render();
      const task=typeof x4StartProgress==="function"?x4StartProgress():null;
      try{
        await request("emmc-cache-policy",{confirm:true,enabled});
        checked=await request("emmc-check");saveCheck(checked);selected.clear();opened=false;categoryEnabled=false;
      }catch{checked=null;warning(label("Изменение не подтверждено. Повторите проверку; возможно, APT занят или есть другая настройка.","Change not verified. Check again; APT may be busy or another setting may exist."));}
      finally{task?.finish();busy=false;render();}
    }

    function renderCleanup(){
          const status=statusText(checked.status);if(status)panel.append(el("p",status,"emmc-result"));
          if(checked.catalog_published_at&&["offline","bundled","stale"].includes(checked.status)){
            const published=new Date(checked.catalog_published_at);
            if(!isNaN(published.getTime()))panel.append(el("p",label("Каталог: ","Catalog: ")+published.toLocaleString(activeLanguage==="ru"?"ru-RU":"en-US"),"emmc-result"));
          }
          const policy=checked.cache_policy;
          if(policy){
            const managed=policy.managed==="managed",conflict=policy.managed==="conflict";
            const state=policy.disabled===true?label("Отключено","Disabled"):policy.disabled===false?label("Разрешено","Enabled"):label("Не подтверждено","Not verified");
            panel.append(el("p",label("Создание бинарного кэша APT: ","APT binary cache creation: ")+state,"emmc-result"));
            if(conflict)panel.append(el("p",label("Файл настройки занят другой конфигурацией. X4 Manager его не изменит.","Configuration file belongs to another configuration. X4 Manager will not change it."),"emmc-result"));
            else if(managed||policy.disabled!==true){
              const button=btn(managed?label("Вернуть настройку APT","Restore APT setting"):label("Не создавать кэш","Prevent cache creation"),()=>setCachePrevention(!managed));
              button.disabled=busy||!checked.can_change_cache_policy||policy.managed==="unavailable";
              panel.append(button);
            }
          }
          const files=checked.files||[];
          if(!files.length&&["fresh","offline","bundled"].includes(checked.status))panel.append(el("p",label("Нет файлов для безопасного удаления.","No files for safe removal.")));
          if(files.length){
            const category=el("div","","emmc-file"),cb=el("input");cb.type="checkbox";
            const categoryName=label("Кэш индексов APT","APT index cache");
            cb.setAttribute("aria-label",categoryName);
            cb.checked=categoryEnabled||selected.size>0;cb.indeterminate=selected.size>0&&selected.size!==files.length;cb.disabled=!checked.can_delete||busy;
            // A category checkbox opens the list, but never chooses files.
            cb.onchange=()=>{categoryEnabled=cb.checked;if(cb.checked)opened=true;else selected.clear();render();};
            const heading=el("button",categoryName,"emmc-category-name");heading.type="button";heading.setAttribute("aria-expanded",String(opened));
            heading.onclick=()=>{opened=!opened;render();};
            category.append(cb,heading,el("small",size(files.reduce((a,f)=>a+f.allocated_bytes,0))));panel.append(category);
            if(opened){
              const list=el("div","","emmc-files");
              files.forEach(f=>{
                const row=el("label","","emmc-file"),input=el("input");input.type="checkbox";input.checked=selected.has(f.path);input.disabled=!checked.can_delete||busy;
                input.onchange=()=>{if(input.checked){selected.add(f.path);categoryEnabled=true;}else selected.delete(f.path);render();};
                row.append(input,el("span",f.path),el("small",size(f.allocated_bytes)));list.append(row);
              });panel.append(list);
            }
          }

    }
