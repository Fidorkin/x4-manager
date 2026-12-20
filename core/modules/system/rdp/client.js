        if(id==="system-rdp"){
          const rdp = card.x4RdpCheck || (card.x4RdpCheck={busy:false, report:null, failed:false});
          const controls=make("div","");
          controls.style.display="flex";
          controls.style.justifyContent="space-between";
          const check=make("button",label("Проверить состояние","Check status"));
          check.type="button";check.className="secondary-button";
          const result=make("div","");
          result.setAttribute("role","status");
          result.setAttribute("aria-live","polite");
          const fix=make("button","");
          fix.type="button";fix.className="secondary-button";
          const install=make("button",label("Установить","Install"));
          const remove=make("button",label("Удалить","Remove"));
          for(const button of [install,remove]){button.type="button";button.className="secondary-button";}
          controls.style.flexWrap="wrap";
          controls.append(check,fix,install,remove);
          section.replaceChildren(controls,result);
          const render=()=>{
            check.disabled=rdp.busy;
            fix.hidden=rdp.busy||rdp.report?.can_repair!==true;
            fix.disabled=fix.hidden;
            install.hidden=install.disabled=rdp.busy||rdp.report?.can_install!==true;
            remove.hidden=remove.disabled=rdp.busy||rdp.report?.can_remove!==true;
            fix.textContent=rdp.retry?label("Исправить повторно","Retry repair"):label("Исправить","Repair");
            result.replaceChildren();
            if(rdp.busy){
              result.append(make("p",rdp.operation?label("Выполняется операция XRDP…","XRDP operation in progress…"):label("Проверка…","Checking…")));return;
            }
            if(rdp.failed){
              result.append(make("p",label("Проверка не выполнена.","Check failed.")));return;
            }
            const data=rdp.report;
            if(!data)return;
            const packageStatus=({absent:label("Не установлен","Not installed"),installed:data.service==="active"&&data.port_listening===true?label("Работает","Running"):label("Установлен, требуется проверка","Installed, check needed"),partial:label("Неполная установка","Incomplete installation"),unknown:label("Нет данных","Unknown")})[data.package];
            if(packageStatus)result.append(make("p","XRDP: "+packageStatus));
            if(rdp.operationFailed)result.append(make("p",label("Операция не подтверждена. Проверьте состояние и доступность пакетов Debian.","Operation not verified. Check status and Debian package availability.")));
            if(data.package==="absent"){
              if(!data.can_install)result.append(make("p",label("Установка недоступна: проверьте ONLINE, модель, состояние печати, порт и помощник.","Installation unavailable: check ONLINE, model, print state, port and helper.")));
              result.append(make("p",label("Установка XRDP и Xorg из системных репозиториев. Используйте локальную сеть или VPN; правило брандмауэра не добавляется.","Installs XRDP and Xorg from system repositories. Use LAN or VPN; no firewall rule is added.")));
              return;
            }
            const list=make("dl","");list.className="data-list";
            const unknown=label("Нет данных","Unknown");
            const rows=[
              ["Debian",data.debian,data.debian==="10"],
              [label("Раздел /var/log","/var/log mount"),data.log_mount,data.log_mount==="/dev/zram1"],
              [label("Пользователь XRDP","XRDP user"),data.user,data.user==="xrdp"],
              [label("Группа XRDP","XRDP group"),data.group,data.group==="xrdp"],
              [label("Журнал","Log"),({present:label("На месте","Present"),missing:label("Отсутствует","Missing"),invalid:label("Неверный тип файла","Invalid file type"),unexpected_permissions:label("Другие права доступа","Unexpected permissions")})[data.log],data.log==="present"],
              [label("Служба XRDP","XRDP service"),data.service,data.service==="active"],
              [label("Порт 3389","Port 3389"),data.port_listening===true?label("Прослушивается","Listening"):data.port_listening===false?label("Не прослушивается","Not listening"):null,data.port_listening===true]
            ];
            for(const [name,value,ok] of rows){
              const row=make("div",""), pill=make("span",value||unknown);
              pill.className="status-pill"+(value?(ok?" status-good":" status-bad"):"");
              row.append(make("dt",name),make("dd",""));row.lastChild.append(pill);list.append(row);
            }
            result.append(list);
            if(rdp.retry){
              result.append(make("p",label("Исправление не подтверждено. Проверьте результаты выше.","Repair not verified. Review the results above.")));
            }else if(data.known_pattern&&!data.can_repair){
              result.append(make("p",label("Проверьте модель, состояние печати, настройки XRDP и версию помощника.","Check the model, print state, XRDP configuration and helper version.")));
            }
          };
          rdp.render=render;
          const request=async(action,body)=>{
            const response=await fetch("/api/components",{method:"POST",headers:{"X-X4-Action":action,"Content-Type":"application/json"},body:JSON.stringify(body)});
            if(!response.ok)throw Error("request_failed");
            return response.json();
          };
          const run=async(operation)=>{
            if(rdp.busy||(operation&&rdp.report?.["can_"+operation]!==true))return;
            const repair=operation==="repair";
            rdp.operation=operation;
            rdp.operationFailed=false;
            rdp.busy=true;rdp.report=null;rdp.failed=false;rdp.render();
            try{
              if(repair){
                rdp.retry=true;
                try{rdp.retry=(await request("rdp-repair",{confirm:true})).ok!==true;}
                catch{ /* Recheck even if the response was lost. */ }
              }
              if(operation&& !repair){
                rdp.operationFailed=true;
                try{rdp.operationFailed=(await request("rdp-"+operation,{confirm:true})).ok!==true;}catch{}
              }
              rdp.report=await request("rdp-check",{});
              const current=rdp.report;
              if(repair||rdp.retry){
                rdp.retry=!(current.service==="active"&&current.port_listening===true&&current.log==="present");
              }
            }catch{rdp.failed=true;}
            finally{rdp.busy=false;rdp.operation=null;rdp.render();}
          };
          check.onclick=()=>run(false);
          fix.onclick=()=>run("repair");
          install.onclick=()=>run("install");
          remove.onclick=()=>run("remove");
          render();
        }
