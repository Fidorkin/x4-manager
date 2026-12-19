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
          controls.append(check);
          section.replaceChildren(controls,result);
          const render=()=>{
            check.disabled=rdp.busy;
            result.replaceChildren();
            if(rdp.busy){
              result.append(make("p",label("Проверка…","Checking…")));return;
            }
            if(rdp.failed){
              result.append(make("p",label("Проверка не выполнена.","Check failed.")));return;
            }
            const data=rdp.report;
            if(!data)return;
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
            if(data.known_pattern){
              result.append(make("p",label("Совпадает с известной ошибкой журнала XRDP. Автоматическое исправление пока не подключено.","Matches the known XRDP log fault. Automatic repair is not yet enabled.")));
            }
          };
          rdp.render=render;
          check.onclick=async()=>{
            if(rdp.busy)return;
            rdp.busy=true;rdp.report=null;rdp.failed=false;rdp.render();
            try{
              const response=await fetch("/api/components",{method:"POST",headers:{"X-X4-Action":"rdp-check","Content-Type":"application/json"},body:"{}"});
              if(!response.ok)throw Error("check_failed");
              rdp.report=await response.json();
            }catch{rdp.failed=true;}
            finally{rdp.busy=false;rdp.render();}
          };
          render();
        }
