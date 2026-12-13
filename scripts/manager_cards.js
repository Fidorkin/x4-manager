(() => {
  const preview=false, draft=false;
  const ru = () => document.documentElement.lang !== "en";
  const label = (a,b) => ru() ? a : b;
  const cards = new Map(Array.from(document.querySelectorAll("article.card[data-order-id]"), el=>[el.dataset.orderId,el]));
  const labels = {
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
  let state, busy=false;
  for(const card of cards.values())card.style.display="none";
  function paint() {
    if(!state)return;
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
      if(!draft && selected.fields.length && !["home-printer","home-system"].includes(id))header.querySelector("h2").textContent=ru()?selected.ru:selected.en;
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
      if(!draft && selected.fields.length){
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
  settings.prepend(controls);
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
  setInterval(()=>{if(!document.hidden)sync();},60000);
  window.addEventListener("hashchange",()=>{if(location.hash==="#settings")sync();});
})();
