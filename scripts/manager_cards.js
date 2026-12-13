(() => {
  const preview=false, draft=false;
  const ru = () => document.documentElement.lang !== "en";
  const label = (a,b) => ru() ? a : b;
  const cards = new Map(Array.from(document.querySelectorAll("article.card[data-order-id]"), el=>[el.dataset.orderId,el]));
  const repairCommand="(\nset -eu\ngrep -Eq '^VERSION_ID=\"?10\"?$' /etc/os-release\ntest \"$(findmnt -n -o SOURCE -T /var/log)\" = /dev/zram1\ntest \"$(systemctl show -p User --value xrdp)\" = xrdp\ntest \"$(systemctl show -p Group --value xrdp)\" = xrdp\ntest ! -e /var/log/xrdp.log && test ! -L /var/log/xrdp.log || { echo 'XRDP log exists; check journalctl -u xrdp.' >&2; exit 1; }\nif systemctl is-active --quiet xrdp; then exit 1; fi\nsudo install -d /etc/systemd/system/xrdp.service.d\nsudo sh -c 'set -C; umask 022; cat > /etc/systemd/system/xrdp.service.d/20-xrdp-log.conf' <<'X4XRDP'\n[Unit]\nAfter=armbian-zram-config.service armbian-ramlog.service\nRequiresMountsFor=/var/log\n\n[Service]\nExecStartPre=+/bin/sh -c 'echo \"f /var/log/xrdp.log 0640 xrdp xrdp - -\" | /usr/bin/systemd-tmpfiles --create -'\nX4XRDP\nsudo systemctl daemon-reload\nsudo systemctl restart xrdp\nsleep 3\nsystemctl is-active xrdp\nss -H -ltn '( sport = :3389 )' | grep LISTEN\n)";
  const labels = {
    xrdp:["Служба XRDP","XRDP service"],
    address:["IP-адрес","IP address"], os:["Операционная система","Operating system"],
    memory:["Оперативная память","Memory"], python:["Интерпретатор","Interpreter"],
    klipper:["Служба Klipper","Klipper service"], architecture:["Архитектура","Architecture"],
    kernel:["Ядро Linux","Linux kernel"], storage:["Занято","Used"],
    screen:["Makerbase Client","Makerbase Client"], moonraker:["Служба Moonraker","Moonraker service"]
  };
  const make = (tag,text) => {
    const node=document.createElement(tag);
    node.textContent=text;
    return node;
  };
  const status=make("p","");
  status.setAttribute("role","status");
  document.querySelector("main").prepend(status);
  status.hidden=true;
  if(!draft)document.querySelector(".page-footer #footer-system")?.setAttribute("hidden","");
  const notify = text => {
    status.hidden=!text;
    status.textContent=text;
  };
  const versions=document.getElementById("versions-button");
  if(versions){
    const remove=make("button","");
    remove.type="button";
    remove.className="nav-item manager-uninstall";
    remove.style.backgroundColor="#b91c1c";
    remove.style.color="#fff";
    remove.append(make("span","🗑"),make("span",""));
    remove.lastChild.className="nav-label";
    function updateRemoveLabel(){
      const title=label("Удалить X4 Manager","Uninstall X4 Manager");
      remove.lastChild.textContent=title;
      remove.title=title;
      remove.setAttribute("aria-label",title);
    }
    updateRemoveLabel();
    new MutationObserver(updateRemoveLabel).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
    versions.before(remove);
    remove.onclick=()=>{
      const dialog=make("dialog","");
      dialog.append(make("h2",remove.title));
      dialog.append(make("p",label(
        "Будут удалены приложение, расширения, данные и копии внутри /home/mks/x4-manager, а также служба автозапуска Manager.",
        "The application, extensions, data and backups inside /home/mks/x4-manager and the Manager startup service will be removed."
      )));
      dialog.append(make("p",label("Создай одноразовый код в PuTTY от имени mks и подтверди запуск через sudo, если потребуется. Код действует около трёх минут.","Generate a one-time code over SSH as mks and approve the sudo request if prompted. The code expires in about three minutes.")));
      dialog.append(make("pre","python3 -B /home/mks/x4-manager/app/core/manager_cards.py authorize-uninstall"));
      const token=make("input","");
      token.type="password";
      token.autocomplete="off";
      token.maxLength=32;
      token.setAttribute("aria-label",label("Одноразовый код","One-time code"));
      const confirm=make("button",label("Удалить полностью","Uninstall completely"));
      confirm.type="button";
      confirm.style.backgroundColor="#b91c1c";
      confirm.style.color="#fff";
      const cancel=make("button",label("Отмена","Cancel"));
      cancel.type="button";
      cancel.onclick=()=>dialog.close();
      const status=make("p","");
      status.setAttribute("role","status");
      confirm.onclick=async()=>{
        if(!/^[A-Za-z0-9_-]{32}$/.test(token.value.trim())){
          status.textContent=label("Введи одноразовый код из PuTTY.","Enter the one-time code from SSH.");
          return;
        }
        confirm.disabled=true;
        const code=token.value.trim();
        token.value="";
        let scheduled=false;
        try{
          const reply=await fetch("/api/manager-cards",{
            method:"POST",headers:{"Content-Type":"application/json","X-X4-Action":"uninstall"},
            body:JSON.stringify({token:code,confirm:true})
          });
          const data=await reply.json();
          if(!reply.ok || !data.scheduled)throw Error(data.error);
          scheduled=true;
          status.textContent=label(
            "Удаление запланировано. Страница перестанет открываться. Результат можно посмотреть по SSH командой journalctl -u x4-manager-uninstall.service.",
            "Uninstallation is scheduled. This page will become unavailable. Check the result over SSH with journalctl -u x4-manager-uninstall.service."
          );
          cancel.textContent=label("Закрыть","Close");
          token.disabled=true;
        }catch(error){
          status.textContent=error.message==="authorization_required"?label("Получи новый одноразовый код.","Generate a new one-time code."):label(
            "Удаление не запустилось. Проверь доступ mks к sudo. Если код истёк, получи новый в PuTTY.",
            "Uninstallation did not start. Check sudo access for mks. If the code has expired, get a new one over SSH."
          );
        }finally{
          confirm.disabled=scheduled;
        }
      };
      dialog.append(token,cancel,confirm,status);
      dialog.addEventListener("close",()=>dialog.remove(),{once:true});
      document.body.append(dialog);
      dialog.showModal();
      cancel.focus();
    };
  }
  let state, busy=false;
  for(const card of cards.values())card.style.display="none";
  function paint() {
    if(!state)return;
    for(const [id,key] of Object.entries({"demo-printer-ip":"address","demo-memory":"memory","demo-python-env":"pythonEnv"})){
      const element=document.getElementById(id);
      if(element)element.textContent=state.values?.[key] || "—";
    }
    for(const [id,item] of Object.entries(state.items)){
      if(item.schema!==2 || cards.has(id))continue;
      const grid=document.querySelector('[data-view="'+item.module+'"] .card-grid');
      if(!grid)continue;
      const card=make("article","");
      card.className="card";
      card.dataset.orderId=id;
      const header=make("div","");
      header.className="card-header";
      const version=make("span","");
      version.className="card-version";
      header.append(make("h2",""),version);
      const body=make("div","");
      body.className="card-body";
      card.append(header,body);
      grid.append(card);
      cards.set(id,card);
    }
    for(const [id,card] of cards){
      const item=state.items[id];
      const next=state.drafts?.[id];
      const header=card.querySelector(".card-header");
      const version=header.querySelector(".card-version");
      const body=card.querySelector(".card-body");
      card.querySelectorAll("[data-release]").forEach(node=>node.remove());
      card.hidden=!draft && !item;
      if(!preview && !item)card.inert=true;
      else card.inert=false;
      card.style.display=card.hidden?"none":"";
      if(card.hidden)continue;
      const selected=draft?next:item;
      if(!selected)continue;
      if(version)version.textContent="v"+selected.version;
      const disabled=!preview && !state.catalog[id];
      if((selected.schema===2 || selected.fields.length) && !["home-printer","home-system"].includes(id))header.querySelector("h2").textContent=ru()?selected.ru:selected.en;
      body.inert=disabled;
      body.hidden=disabled || card.classList.contains("is-collapsed");
      const fold=header.querySelector(".card-collapse");
      if(fold)fold.disabled=disabled;
      if(disabled){
        const note=make("p",label("Данное расширение отключено","This extension is disabled"));
        note.dataset.release="";
        note.className="card-body";
        card.classList.remove("is-collapsed");
        card.append(note);
        continue;
      }
      if(selected.schema===2){
        const section=make("div","");
        section.dataset.release="";
        section.append(make("p",ru()?selected.description.ru:selected.description.en));
        if(selected.view){
          const frame=make("iframe","");
          frame.setAttribute("sandbox","allow-scripts");
          frame.title=ru()?selected.ru:selected.en;
          frame.width="100%";
          frame.height="240";
          frame.src="/extension-view/"+encodeURIComponent(id);
          section.append(frame);
        }
        if(selected.action==="repair-xrdp-log"){
          const help=make("p",label("Получите одноразовый код в PuTTY. Он действует 3 минуты.","Get a one-time code over SSH. It expires after three minutes."));
          const authorize=make("pre","python3 -B /home/mks/x4-manager/app/core/manager_cards.py authorize-rdp");
          const token=make("input","");
          token.type="password";
          token.autocomplete="off";
          token.setAttribute("aria-label",label("Одноразовый код","One-time code"));
          const repair=make("button",label("Исправить RDP","Repair RDP"));
          const result=make("pre","");
          result.setAttribute("role","status");
          repair.onclick=async()=>{
            if(busy)return;
            busy=true;
            repair.disabled=true;
            result.textContent=label("Проверяю XRDP…","Checking XRDP…");
            const code=token.value.trim();
            token.value="";
            try{
              const response=await fetch("/api/manager-cards",{
                method:"POST",headers:{"Content-Type":"application/json","X-X4-Action":"repair-rdp"},
                body:JSON.stringify({token:code})
              });
              const data=await response.json();
              if(!response.ok)throw Error(data.error);
              result.textContent=(data.ok?label("XRDP запущен, порт 3389 открыт.","XRDP is running and listening on port 3389."):label("Исправление не применилось. Проверьте условия и вывод команды.","Repair did not complete. Check the prerequisites and output."))+"\n"+data.output;
            }catch(error){
              result.textContent=error.message==="authorization_required"?label("Получите новый одноразовый код.","Get a new one-time code."):label("Ошибка исправления XRDP.","XRDP repair failed.")+" "+error.message;
            }finally{
              busy=false;
              repair.disabled=false;
            }
          };
          section.append(help,authorize,token,repair,result);
          const manual=make("details","");
          manual.append(make("summary",label("Исправление вручную через PuTTY","Manual repair over SSH")));
          const command=make("textarea",repairCommand);
          command.readOnly=true;
          command.rows=6;
          command.style.width="100%";
          command.setAttribute("aria-label",label("Команда исправления XRDP","XRDP repair command"));
          const copy=make("button",label("Копировать команду исправления","Copy repair command"));
          copy.onclick=()=>{
            command.select();
            if(document.execCommand("copy"))copy.textContent=label("Скопировано","Copied");
          };
          manual.append(command,copy);
          section.append(manual);
        }
        body.append(section);
      }
      if(selected.fields.length){
        const list=make("dl","");
        list.className="data-list";
        list.dataset.release="";
        for(const key of selected.fields){
          if(!labels[key])continue;
          const row=make("div","");
          row.append(make("dt",label(...labels[key])),make("dd",state.values?.[key] || "—"));
          list.append(row);
        }
        body.append(list);
      }

    }
  }
  // Core refreshes system information and version labels every 30 seconds.
  const watcher=new MutationObserver(()=>{
    if(!state)return;
    for(const [id,card] of cards){
      const version=card.querySelector(".card-version");
      const item=(draft?state.drafts:state.items)[id];
      if(version && item && version.textContent!=="v"+item.version)version.textContent="v"+item.version;
    }
  });
  for(const card of cards.values()){
    const version=card.querySelector(".card-version");
    if(version)watcher.observe(version,{childList:true});
  }
  new MutationObserver(paint).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  const settings=document.querySelector('[data-view="settings"]');
  const controls=make("div","");
  settings.append(controls);
  async function sync(id){
    if(busy)return;
    busy=true;
    try{
      const response=await fetch("/api/manager-cards",id?{
        method:"POST",headers:{"Content-Type":"application/json","X-X4-Action":"install"},
        body:JSON.stringify({id,revision:state.revision})
      }:{cache:"no-store"});
      if(!response.ok)throw Error();
      const result=await response.json();
      state=result;
      paint();
      notify("");
      controls.replaceChildren(make("h2",label("Расширения","Extensions")));
      const refresh=make("button",label("Проверить обновления","Check for updates"));
      refresh.onclick=()=>sync();
      controls.append(refresh);
      if(!state.online)controls.append(make("p",label("Нет связи с каталогом","Catalog offline")));
      for(const [key,entry] of Object.entries(state.catalog)){
        const installed=state.items[key];
        if(installed?.version===entry.version)continue;
        const row=make("p",(ru()?entry.ru:entry.en)+" · v"+entry.version+" ");
        const button=make("button",installed?label("Обновить","Update"):label("Скачать и установить","Download and install"));
        button.disabled=!state.online;
        button.onclick=()=>{
          if(busy)return;
          button.disabled=true;
          button.textContent=label("Загрузка и установка…","Downloading and installing…");
          sync(key).finally(()=>{button.disabled=false;button.textContent=installed?label("Обновить","Update"):label("Скачать и установить","Download and install");});
        };
        row.append(button);
        controls.append(row);
      }
    }catch{
      notify(label("Ошибка расширений. Повторите проверку.","Extension error. Check again."));
    }finally{busy=false;}
  }
  document.querySelectorAll("[data-language]").forEach(button=>button.addEventListener("click",()=>sync()));
  sync();
  setInterval(()=>{if(!document.hidden && !document.activeElement?.closest("[data-release]"))sync();},60000);
  window.addEventListener("hashchange",()=>{if(location.hash==="#settings")sync();});
})();
