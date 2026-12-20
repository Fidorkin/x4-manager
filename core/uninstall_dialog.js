    remove.onclick=()=>{
      const dialog=make("dialog","");
      dialog.className="version-dialog uninstall-dialog";
      dialog.setAttribute("aria-labelledby","uninstall-dialog-title");
      const head=make("div","");head.className="version-dialog-head";
      const title=make("h2",remove.title);title.id="uninstall-dialog-title";
      const close=make("button","×");close.type="button";close.className="icon-button";
      close.setAttribute("aria-label",label("Закрыть","Close"));
      head.append(title,close);
      const body=make("div","");body.className="version-dialog-body";
      const options=make("fieldset","");options.className="uninstall-options";
      options.append(make("legend",label("Что удалить","Items to remove")));
      const selected=[
        [1,"Приложение, автозапуск, данные и расширения","Application, startup service, data and extensions"],
        [2,"Архивы и файлы установщика","Archives and installer files"],
        [4,"Резервные копии Manager","Manager backups"]
      ].map(([mask,ru,en])=>{
        const row=make("label","");
        const box=make("input","");
        box.type="checkbox";
        box.checked=true;
        row.append(box,make("span",label(ru,en)));
        options.append(row);
        return [mask,box];
      });
      const actions=make("div","");actions.className="uninstall-actions";
      const cancel=make("button",label("Отмена","Cancel"));
      cancel.type="button";cancel.className="secondary-button";
      const confirm=make("button",label("Удалить выбранное","Remove selected"));
      confirm.type="button";confirm.className="secondary-button uninstall-confirm";
      const result=make("p","");result.className="uninstall-feedback";
      result.setAttribute("role","status");result.setAttribute("aria-live","polite");result.hidden=true;
      const selection=()=>selected.reduce((sum,[mask,box])=>sum+(box.checked?mask:0),0);
      let pending=false,scheduled=false;
      const phase=make("span","");phase.className="x4-operation-stage";phase.setAttribute("role","status");phase.hidden=true;
      let task;
      const setPhase=text=>{task?.step();phase.textContent=text;};
      // The service schedules its own removal with a four-second timer.
      // Wait until it is unreachable before reloading the same address.
      const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
      const awaitServiceStop=async()=>{
        await delay(5000);
        let misses=0;
        for(let attempt=0;attempt<15;attempt++){
          const controller=new AbortController();
          const timer=setTimeout(()=>controller.abort(),3000);
          try{
            await fetch("/api/system",{method:"GET",cache:"no-store",signal:controller.signal});
            misses=0; // Any HTTP response means the service is still reachable.
          }catch{
            if(++misses>=2){
              setPhase(label("Перезагрузка страницы…","Reloading the page…"));
              result.hidden=false;
              result.textContent=label("Связь с Manager потеряна. Перезагрузка страницы…","Manager is unreachable. Reloading the page…");
              location.reload();
              return;
            }
          }finally{clearTimeout(timer);}
          await delay(1500);
        }
        result.hidden=false;
        result.textContent=label("Удаление запланировано, но работоспособность страницы не изменилась. Проверьте состояние службы через PuTTY.","Removal was scheduled, but the page is still reachable. Check the service through SSH.");
      };
      const dismiss=()=>{if(!pending)dialog.close();};
      close.onclick=dismiss;cancel.onclick=dismiss;
      options.onchange=()=>{confirm.disabled=pending||scheduled||!selection();};
      confirm.onclick=async()=>{
        if(pending||scheduled||!selection())return;
        const mask=selection();pending=true;
        task=typeof x4StartProgress==="function"?x4StartProgress():null;
        confirm.disabled=true;options.disabled=true;close.disabled=true;cancel.disabled=true;
        confirm.className="secondary-button uninstall-confirm x4-operation-button busy";confirm.setAttribute("aria-busy","true");confirm.textContent=label("Выполняется…","Working…");
        phase.hidden=false;setPhase(label("Подготовка удаления…","Preparing removal…"));
        result.hidden=true;result.textContent="";
        try{
          const answer=await post("uninstall",{mask});
          if(!answer.ok)throw Error(answer.output);
          scheduled=true;
          result.hidden=true;
          result.textContent="";
          cancel.textContent=label("Закрыть","Close");
          if(mask&1){
            setPhase(label("Ожидание остановки X4 Manager…","Waiting for X4 Manager to stop…"));
            await awaitServiceStop();
          }
        }catch(error){
          result.hidden=false;result.textContent=maintenanceError(error);
          options.disabled=false;
        }finally{
          task?.finish();pending=false;close.disabled=false;cancel.disabled=false;
          confirm.className="secondary-button uninstall-confirm";confirm.setAttribute("aria-busy","false");confirm.textContent=label("Удалить выбранное","Remove selected");phase.hidden=true;
          confirm.disabled=scheduled||!selection();
          cancel.focus();
        }
      };
      actions.append(confirm,phase,cancel);
      body.append(options,result,actions);
      dialog.append(head,body);
      dialog.addEventListener("cancel",event=>{if(pending)event.preventDefault();});
      dialog.addEventListener("click",event=>{if(event.target===dialog)dismiss();});
      dialog.addEventListener("close",()=>{dialog.remove();remove.focus();},{once:true});
      document.body.append(dialog);
      dialog.showModal();
      cancel.focus();
    };
