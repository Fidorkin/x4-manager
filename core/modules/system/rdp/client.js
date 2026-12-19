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
          controls.append(check,fix);
          section.replaceChildren(controls,result);
          const render=()=>{
            check.disabled=rdp.busy;
            fix.hidden=rdp.busy||rdp.report?.can_repair!==true;
            fix.disabled=fix.hidden;
            fix.textContent=rdp.retry?label("Исправить повторно","Retry repair"):label("Исправить","Repair");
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
          const run=async(repair)=>{
            if(rdp.busy||(repair&&rdp.report?.can_repair!==true))return;
            rdp.busy=true;rdp.report=null;rdp.failed=false;rdp.render();
            try{
              if(repair){
                rdp.retry=true;
                try{rdp.retry=(await request("rdp-repair",{confirm:true})).ok!==true;}
                catch{ /* Recheck even if the response was lost. */ }
              }
              rdp.report=await request("rdp-check",{});
              const current=rdp.report;
              if(repair||rdp.retry){
                rdp.retry=!(current.service==="active"&&current.port_listening===true&&current.log==="present");
              }
            }catch{rdp.failed=true;}
            finally{rdp.busy=false;rdp.render();}
          };
          check.onclick=()=>run(false);
          fix.onclick=()=>run(true);
          render();
        }
