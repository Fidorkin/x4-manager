        if(id==="system-rdp"){
          const rdp = card.x4RdpCheck || (card.x4RdpCheck={busy:false, report:null, failed:false});
          const controls=make("div","");
          controls.className="rdp-controls";
          const check=make("button",label("Проверить состояние","Check status"));
          check.type="button";check.className="secondary-button rdp-check";
          const result=make("div","");
          result.setAttribute("role","status");
          result.setAttribute("aria-live","polite");
          const fix=make("button","");
          fix.type="button";fix.className="secondary-button";
          const install=make("button",label("Установить","Install"));
          const remove=make("button",label("Удалить","Remove"));
          const repositories=make("button",label("Исправить","Repair"));
          for(const button of [install,remove,repositories]){button.type="button";button.className="secondary-button";}
          const onlineHint=make("span",label("Включите ONLINE для загрузки пакетов.","Enable ONLINE to download packages."));
          onlineHint.className="rdp-stage";
          onlineHint.setAttribute("role","status");
          const stage=make("span","");
          stage.className="rdp-stage";
          stage.setAttribute("role","status");
          stage.setAttribute("aria-live","polite");
          const stages={
            check:label("Проверка состояния…","Checking status…"),
            backup:label("Создание резервной копии…","Creating backup…"),
            archive_download_verify:label("Скачивание и проверка индексов APT…","Downloading and verifying APT indices…"),
            archive_verify:label("Проверка доступности пакетов…","Checking package availability…"),
            switch_repositories:label("Переключение репозиториев…","Switching repositories…"),
            apt_plan:label("Проверка плана APT…","Checking APT plan…"),
            apt_apply:label("Загрузка и установка пакетов…","Downloading and installing packages…"),
            download:label("Скачивание пакетов…","Downloading packages…"),
            unpack:label("Распаковка пакетов…","Unpacking packages…"),
            configure:label("Установка и настройка пакетов…","Installing and configuring packages…"),
            remove:label("Удаление XRDP…","Removing XRDP…"),
            repair_config:label("Исправление конфигурации XRDP…","Repairing XRDP configuration…"),
            start_service:label("Запуск службы XRDP…","Starting XRDP service…"),
            verify:label("Проверка результата…","Verifying result…")
          };
          controls.append(check,fix,install,onlineHint,remove,stage);
          section.replaceChildren(controls,result);
          const render=()=>{
            check.disabled=rdp.busy;
            check.className="secondary-button rdp-check"+(rdp.busy?" busy":"");
            check.setAttribute("aria-busy",String(rdp.busy));
            check.textContent=rdp.busy?(rdp.operation?label("Выполняется…","Working…"):label("Проверка…","Checking…")):label("Проверить состояние","Check status");
            repositories.hidden=repositories.disabled=rdp.busy||rdp.report?.can_repositories!==true;
            fix.hidden=rdp.busy||rdp.failed||rdp.report?.can_repair!==true;
            fix.disabled=fix.hidden;
            install.hidden=rdp.busy||rdp.report?.package!=="absent"&&rdp.report?.can_install!==true;
            install.disabled=rdp.busy||rdp.report?.can_install!==true;
            onlineHint.hidden=rdp.busy||rdp.failed||install.hidden||rdp.report?.blocked_reason!=="offline";
            remove.hidden=remove.disabled=rdp.busy||rdp.report?.can_remove!==true;
            fix.textContent=rdp.retry?label("Исправить повторно","Retry repair"):label("Исправить","Repair");
            stage.hidden=!rdp.busy;
            stage.textContent=rdp.busy?(stages[rdp.stage]||stages.check):"";
            result.replaceChildren();
            if(rdp.busy){
              return;
            }
            if(rdp.failed){
              result.append(make("p",label("Проверка не выполнена.","Check failed.")));return;
            }
            const data=rdp.report;
            if(!data)return;
            const packageStatus=({absent:label("Не установлен","Not installed"),installed:data.service==="active"&&data.port_listening===true?label("Работает","Running"):label("Установлен, требуется проверка","Installed, check needed"),partial:label("Неполная установка","Incomplete installation"),unknown:label("Нет данных","Unknown")})[data.package];
            if(packageStatus)result.append(make("p","XRDP: "+packageStatus));

            if(rdp.operationFailed)result.append(make("p",rdp.failureReason==="archive_verification"?
              label("Не удалось проверить архивы Debian и пакеты XRDP. Проверьте сеть, системные ключи APT и настройки репозиториев.","Could not verify Debian archives and XRDP packages. Check network, APT keys and repository configuration."):
              label("Операция не подтверждена. Проверьте состояние APT или службы XRDP.","Operation not verified. Check APT or the XRDP service.")));
            if(data.repositories==="legacy"){
              result.append(make("p",label("Заводские репозитории Debian 10 Buster больше недоступны.","Factory Debian 10 Buster repositories are no longer available.")),
                            make("p",label("Переключение Debian 10 на архивные репозитории archive.debian.org.","Switch Debian 10 to archive.debian.org repositories.")));
            }
            const reasons={helper:label("Необходимо обновить системный помощник: запустите обычную команду установки Manager через PuTTY.","Update the system helper using the normal Manager installation command in PuTTY."),
              model:label("Не подтверждена модель принтера.","Printer model not confirmed."),
              busy_or_unavailable:label("Принтер занят или состояние печати не подтверждено.","Printer busy or print state unknown."),
              repository_format:label("Неизвестный формат настроек APT. Автоматическое исправление недоступно.","Unsupported APT configuration. Automatic repair unavailable."),
              repositories:label("Сначала исправьте репозитории Debian 10.","Repair Debian 10 repositories first.")};
            if(data.blocked_reason&&reasons[data.blocked_reason]){
              const reason=make("p",reasons[data.blocked_reason]);
              if(data.can_repositories===true){reason.className="rdp-repository-reason";reason.append(repositories);}
              result.append(reason);
            }else if(data.can_repositories===true){
              const reason=make("p",label("Сначала исправьте репозитории Debian 10.","Repair Debian 10 repositories first."));
              reason.className="rdp-repository-reason";reason.append(repositories);result.append(reason);
            }
            if(data.package==="absent"){
              if(!data.can_install&&!data.blocked_reason){
                const why=data.port_listening===true?
                  label("Порт 3389 занят.","Port 3389 is in use."):
                  data.port_listening!==false?
                    label("Не удалось проверить порт 3389.","Could not verify port 3389."):
                    data.unit==="masked"?
                      label("Служба XRDP заблокирована; штатная маска удаления Debian не подтверждена.","XRDP is masked; a normal Debian removal mask could not be verified."):
                    data.unit!=="not-found"?
                      label("После удаления осталась служба XRDP или её состояние не определено.","The XRDP service remains after removal or its state is unknown."):
                      label("Установка недоступна для этой системы.","Installation unavailable for this system.");
                result.append(make("p",label("Установка недоступна. ","Installation unavailable. ")+why));
                if(data.unit)result.append(make("p",label("Состояние службы: ","Service state: ")+data.unit));
              }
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
            if(data.persistent_candidate||data.known_pattern){
              rows.push([label("Защита журнала при перезагрузке","Boot log protection"),({installed:label("Настроена","Configured"),absent:label("Не настроена","Not configured"),blocked:label("Требуется проверка","Check needed")})[data.boot_log_fix],data.boot_log_fix==="installed"]);
            }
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
            const response=await fetch("/api/components",{method:"POST",headers:{"X-X4-Action":action,"Content-Type":"application/json","Accept":"application/x-ndjson"},body:JSON.stringify(body)});
            if(!response.ok)throw Error("request_failed");
            if(!response.headers?.get("Content-Type")?.includes("application/x-ndjson")||!response.body)return response.json();
            const reader=response.body.getReader(),decoder=new TextDecoder();
            let pending="",outcome,complete=false;
            const update=line=>{
              if(!line)return;
              const data=JSON.parse(line);
              if(Object.prototype.hasOwnProperty.call(stages,data.stage)){
                const next=action==="rdp-check"&&rdp.operation?"verify":data.stage;
                if(next!==rdp.stage)rdp.progress?.step();
                rdp.stage=next;rdp.render();
              }
              if(Object.prototype.hasOwnProperty.call(data,"result")){complete=true;outcome=data.result;}
            };
            try{
              for(;;){
                const {value,done}=await reader.read();
                pending+=decoder.decode(value,{stream:!done});
                const lines=pending.split("\n");pending=lines.pop();
                for(const line of lines)update(line);
                if(pending.length>65536)throw Error("invalid_progress");
                if(done){update(pending);break;}
              }
              if(!complete)throw Error("incomplete_progress");
              return outcome;
            }finally{reader.releaseLock();}
          };
          const run=async(operation)=>{
            if(rdp.busy||(operation&&rdp.report?.["can_"+operation]!==true))return;
            const repair=operation==="repair";
            rdp.progress=typeof x4StartProgress==="function"?x4StartProgress():null;
            rdp.operation=operation;
            rdp.operationFailed=false;rdp.failureReason=null;
            rdp.stage="check";rdp.busy=true;rdp.report=null;rdp.failed=false;rdp.render();
            try{
              if(repair){
                rdp.retry=true;
                try{rdp.retry=(await request("rdp-repair",{confirm:true})).ok!==true;}
                catch{ /* Recheck even if the response was lost. */ }
              }
              if(operation&& !repair){
                rdp.operationFailed=true;
                try{const outcome=await request("rdp-"+operation,{confirm:true});rdp.operationFailed=outcome.ok!==true;rdp.failureReason=outcome.reason;}catch{}
              }
              if(operation&&rdp.stage!=="verify")rdp.progress?.step();
              rdp.stage=operation?"verify":"check";rdp.render();
              rdp.report=await request("rdp-check",{});
              const current=rdp.report;
              if(!current||current.ok===false)throw Error("check_failed");
              if(repair||rdp.retry){
                rdp.retry=!(current.service==="active"&&current.port_listening===true&&current.log==="present"&&
                  (!(current.persistent_candidate||current.known_pattern)||current.boot_log_fix==="installed"));
              }
            }catch{rdp.failed=true;}
            finally{rdp.progress?.finish();rdp.progress=null;rdp.busy=false;rdp.operation=null;rdp.stage=null;rdp.render();}
          };
          check.onclick=()=>run(false);
          fix.onclick=()=>run("repair");
          install.onclick=()=>run("install");
          remove.onclick=()=>run("remove");
          repositories.onclick=()=>run("repositories");
          render();
        }
