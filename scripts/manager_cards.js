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
  // SHA-256/HMAC fallback for the printer's local HTTP interface.
  const hashConstants=Uint32Array.from([
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
  ]);
  const rotate=(value,count)=>(value>>>count)|(value<<(32-count));
  function sha256(data){
    const padded=new Uint8Array(Math.ceil((data.length+9)/64)*64);
    padded.set(data);padded[data.length]=128;
    const input=new DataView(padded.buffer);
    input.setUint32(padded.length-4,data.length*8);
    const hash=Uint32Array.of(0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19);
    const words=new Uint32Array(64);
    for(let offset=0;offset<padded.length;offset+=64){
      for(let i=0;i<16;i++)words[i]=input.getUint32(offset+i*4);
      for(let i=16;i<64;i++){
        const a=words[i-15],b=words[i-2];
        words[i]=words[i-16]+(rotate(a,7)^rotate(a,18)^(a>>>3))+words[i-7]+(rotate(b,17)^rotate(b,19)^(b>>>10));
      }
      let [a,b,c,d,e,f,g,h]=hash;
      for(let i=0;i<64;i++){
        const first=(h+(rotate(e,6)^rotate(e,11)^rotate(e,25))+((e&f)^(~e&g))+hashConstants[i]+words[i])>>>0;
        const second=((rotate(a,2)^rotate(a,13)^rotate(a,22))+((a&b)^(a&c)^(b&c)))>>>0;
        h=g;g=f;f=e;e=(d+first)>>>0;d=c;c=b;b=a;a=(first+second)>>>0;
      }
      [a,b,c,d,e,f,g,h].forEach((value,i)=>{hash[i]+=value;});
    }
    const result=new Uint8Array(32);
    const output=new DataView(result.buffer);
    hash.forEach((value,i)=>output.setUint32(i*4,value));
    return result;
  }
  function hmac(key,message){
    if(key.length>64)key=sha256(key);
    const inner=new Uint8Array(64+message.length),outer=new Uint8Array(96);
    inner.fill(0x36,0,64);outer.fill(0x5c,0,64);
    key.forEach((value,i)=>{inner[i]^=value;outer[i]^=value;});
    inner.set(message,64);outer.set(sha256(inner),64);
    return sha256(outer);
  }
  async function post(action,body){
    const response=await fetch("/api/manager-cards",{
      method:"POST",headers:{"Content-Type":"application/json","X-X4-Action":action},
      body:JSON.stringify(body)
    });
    const data=await response.json();
    if(!response.ok)throw Error(data.error);
    return data;
  }
  async function maintenance(action,password,mask=0){
    const {nonce,salt}=await post("maintenance-challenge",{request:true});
    const encoder=new TextEncoder(),key=encoder.encode(password);
    let block=hmac(key,encoder.encode(salt+"\x00\x00\x00\x01"));
    const derived=block.slice();
    for(let i=1;i<4096;i++){
      block=hmac(key,block);
      block.forEach((value,j)=>{derived[j]^=value;});
    }
    const proof=Array.from(hmac(derived,encoder.encode(nonce+":"+action+":"+mask)),v=>v.toString(16).padStart(2,"0")).join("");
    return post(action,{nonce,proof,mask});
  }
  function passwordField(){
    const field=make("input","");
    field.type="password";
    field.autocomplete="current-password";
    field.placeholder=label("Пароль обслуживания Manager","Manager maintenance password");
    field.setAttribute("aria-label",field.placeholder);
    return field;
  }
  function maintenanceError(error){
    const messages={
      maintenance_password_missing:label("Пароль обслуживания не настроен. Обнови Manager через установщик и задай пароль.","Maintenance password is missing. Update Manager and set the password in the installer."),
      invalid_maintenance_password:label("Неверный пароль обслуживания или истекло время подтверждения.","Incorrect maintenance password or expired request."),
      uninstall_client_missing:label("Обнови Manager через установщик, чтобы включить удаление из меню.","Update Manager with the installer to enable removal from the menu."),
      uninstall_client_not_allowed:label("Открой Manager на устройстве, с которого запускали установщик.","Open Manager on the device used to run the installer."),
      uninstall_direct_address_required:label("Открой Manager напрямую по IP принтера и порту 8088.","Open Manager directly using the printer IP and port 8088.")
    };
    return messages[error.message] || label("Операция не выполнена.","Operation failed.")+" "+error.message;
  }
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
      const options=make("fieldset","");
      options.append(make("legend",label("Что удалить","Items to remove")));
      const selected=[
        [1,"Приложение, автозапуск, данные и расширения","Application, startup service, data and extensions"],
        [2,"Архивы и файлы установщика, включая x4-manager-downloads","Archives and installer files, including x4-manager-downloads"],
        [4,"Резервные копии Manager","Manager backups"]
      ].map(([mask,ru,en])=>{
        const row=make("label","");
        row.style.display="block";
        const box=make("input","");
        box.type="checkbox";
        box.checked=true;
        row.append(box,document.createTextNode(" "+label(ru,en)));
        options.append(row);
        return [mask,box];
      });
      const cancel=make("button",label("Отмена","Cancel"));
      cancel.type="button";
      cancel.onclick=()=>dialog.close();
      const confirm=make("button",label("Удалить выбранное","Remove selected"));
      confirm.type="button";
      confirm.style.backgroundColor="#b91c1c";
      confirm.style.color="#fff";
      const result=make("pre","");
      result.setAttribute("role","status");
      const selection=()=>selected.reduce((sum,[mask,box])=>sum+(box.checked?mask:0),0);
      options.onchange=()=>{confirm.disabled=!selection();};
      confirm.onclick=async()=>{
        if(!selection())return;
        const mask=selection();
        confirm.disabled=true;
        options.disabled=true;
        try{
          const answer=await post("uninstall",{mask});
          if(!answer.ok)throw Error(answer.output);
          result.textContent=label("Удаление выбранного запланировано.","Removal of the selected items is scheduled.");
          cancel.textContent=label("Закрыть","Close");
        }catch(error){
          result.textContent=maintenanceError(error);
          confirm.disabled=false;
          options.disabled=false;
        }
      };
      dialog.append(options,cancel,confirm,result);
      dialog.addEventListener("close",()=>dialog.remove(),{once:true});
      document.body.append(dialog);
      dialog.showModal();
      cancel.focus();
    };
  }
  let state, busy=false, serverMode=true;
  const oldConnection=document.getElementById("connection-button");
  const modeButton=make("button","ONLINE");
  modeButton.type="button";
  modeButton.className="connection-state";
  modeButton.setAttribute("role","switch");
  function paintMode(){
    modeButton.textContent=serverMode?"ONLINE":"OFFLINE";
    modeButton.dataset.mode=serverMode?"online":"offline";
    modeButton.setAttribute("aria-checked",String(serverMode));
    modeButton.title=label("Подключение к серверу обновлений","Connection to the update server");
    modeButton.setAttribute("aria-label",modeButton.title);
    modeButton.style.color=serverMode?"var(--accent)":"var(--muted)";
  }
  if(oldConnection){
    oldConnection.before(modeButton);
    oldConnection.hidden=true;
    oldConnection.style.display="none";
  }
  paintMode();
  modeButton.onclick=async()=>{
    modeButton.disabled=true;
    try{
      const data=await post("server-mode",{enabled:!serverMode});
      serverMode=data.server_enabled;
      paintMode();
      await sync();
    }catch(error){notify(label("Не удалось изменить режим сервера.","Could not change server mode."));}
    finally{modeButton.disabled=false;}
  };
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
          const field=passwordField();
          const repair=make("button",label("Исправить RDP","Repair RDP"));
          const result=make("pre","");
          result.setAttribute("role","status");
          repair.onclick=async()=>{
            if(busy || !field.value)return;
            const password=field.value;
            field.value="";
            busy=true;
            repair.disabled=true;
            result.textContent=label("Проверяю XRDP…","Checking XRDP…");
            try{
              const data=await maintenance("repair-rdp",password);
              result.textContent=(data.ok?label("XRDP запущен, порт 3389 открыт.","XRDP is running and listening on port 3389."):label("Исправление не применилось.","Repair did not complete."))+"\n"+data.output;
            }catch(error){
              result.textContent=maintenanceError(error);
            }finally{
              busy=false;
              repair.disabled=false;
            }
          };
          section.append(field,repair,result);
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
      serverMode=result.server_enabled!==false;
      paintMode();
      paint();
      notify("");
      controls.replaceChildren(make("h2",label("Расширения","Extensions")));
      const refresh=make("button",label("Проверить обновления","Check for updates"));
      refresh.onclick=()=>sync();
      controls.append(refresh);
      if(!state.online)controls.append(make("p",serverMode?label("Нет связи с каталогом","Catalog unreachable"):label("Подключение к серверу выключено","Server connection is off")));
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
