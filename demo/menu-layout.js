/* Demo menu architecture: Home and Manager Settings are fixed; other items are reorderable. */
(() => {
  const KEY = "x4_manager_menu_layout_v1";
  const groups = {
    equipment: {ru:"Оборудование",en:"Hardware",items:[["hardware","/hardware"],["firmware","/firmware"],["display","/display"]]},
    diagnostics: {ru:"Диагностика",en:"Diagnostics",items:[["diagnostics","/diagnostics"]]},
    configuration: {ru:"Конфигурация",en:"Configuration",items:[["configuration","/configuration"],["local_packages","/packages"]]},
    maintenance: {ru:"Обслуживание",en:"Maintenance",items:[["maintenance","/maintenance"],["updates","/updates"]]},
    online: {ru:"Онлайн-сервисы",en:"Online services",items:[["printer_model","/settings"],["shops","/shops"],["announcements","/announcements"]]},
    help: {ru:"Справка",en:"Help",items:[["help","/help"],["contribute","/contribute"]]}
  };
  const defaults = Object.keys(groups);
  const lang = () => document.documentElement.lang === "ru" ? "ru" : "en";
  const t = key => typeof window.t === "function" ? window.t(key) : key;
  const copy = () => ({modules:defaults.slice(),extensions:Object.fromEntries(defaults.map(id=>[id,groups[id].items.map(x=>x[1])]))});
  function load(){
    const fallback=copy();
    try{
      const value=JSON.parse(localStorage.getItem(KEY));
      if(!value||!Array.isArray(value.modules))return fallback;
      const modules=[...new Set(value.modules.filter(id=>defaults.includes(id)))];
      defaults.forEach(id=>{if(!modules.includes(id))modules.push(id);});
      const extensions={};
      for(const id of defaults){
        const valid=(Array.isArray(value.extensions?.[id])?value.extensions[id]:[]).filter(href=>groups[id].items.some(x=>x[1]===href));
        extensions[id]=[...new Set(valid)];
        groups[id].items.forEach(x=>{if(!extensions[id].includes(x[1]))extensions[id].push(x[1]);});
      }
      return {modules,extensions};
    }catch{return fallback;}
  }
  let state=load();
  const moduleName=id=>groups[id][lang()];
  const itemName=href=>{
    for(const group of Object.values(groups)){const item=group.items.find(x=>x[1]===href);if(item)return t(item[0]);}
    return href;
  };
  function persist(){
    try{localStorage.setItem(KEY,JSON.stringify(state));}catch{}
    const status=document.getElementById("menu-layout-status");
    if(status)status.textContent=lang()==="ru"?"Порядок меню сохранён на этом устройстве.":"Menu order saved on this device.";
  }
  function move(list,from,to){
    if(from===to||from<0||to<0||from>=list.length||to>=list.length)return;
    const [item]=list.splice(from,1);list.splice(to,0,item);persist();renderAll();
  }
  function makeButton(text,aria,handler){
    const button=document.createElement("button");button.type="button";button.className="action-button";
    button.textContent=text;button.setAttribute("aria-label",aria);button.title=aria;
    button.addEventListener("click",handler);return button;
  }
  function makeHandle(listKey,index,label){
    const handle=document.createElement("button");
    handle.type="button";handle.className="menu-layout-drag-handle";
    handle.setAttribute("aria-label",(lang()==="ru"?"Перетащить: ":"Drag to reorder: ")+label);
    handle.title=handle.getAttribute("aria-label");
    for(let i=0;i<9;i++)handle.append(document.createElement("span"));
    handle.addEventListener("pointerdown",event=>{
      if(event.pointerType==="mouse"&&event.button!==0)return;
      const origin=handle.closest(".menu-layout-row");
      if(!origin)return;
      event.preventDefault();
      const startX=event.clientX,startY=event.clientY;
      let dragging=false;
      const clear=()=>{
        document.removeEventListener("pointermove",onMove);
        document.removeEventListener("pointerup",onUp);
        document.removeEventListener("pointercancel",onUp);
        document.querySelectorAll(".menu-layout-row").forEach(row=>row.classList.remove("is-dragging","drag-over"));
      };
      const onMove=ev=>{
        if(!dragging&&Math.hypot(ev.clientX-startX,ev.clientY-startY)<5)return;
        dragging=true;origin.classList.add("is-dragging");
        document.querySelectorAll(".menu-layout-row.drag-over").forEach(row=>row.classList.remove("drag-over"));
        const target=document.elementFromPoint(ev.clientX,ev.clientY)?.closest(".menu-layout-row");
        if(target&&target!==origin&&target.dataset.dragList===listKey)target.classList.add("drag-over");
      };
      const onUp=ev=>{
        const target=dragging?document.elementFromPoint(ev.clientX,ev.clientY)?.closest(".menu-layout-row"):null;
        clear();
        if(!target||target===origin||target.dataset.dragList!==listKey)return;
        const list=listKey==="modules"?state.modules:state.extensions[listKey.slice("extensions:".length)];
        move(list,Number(origin.dataset.dragIndex),Number(target.dataset.dragIndex));
      };
      document.addEventListener("pointermove",onMove);
      document.addEventListener("pointerup",onUp);
      document.addEventListener("pointercancel",onUp);
    });
    return handle;
  }
  function settingsUI(){
    const root=document.getElementById("menu-layout-manager");if(!root)return;
    root.replaceChildren();
    const toolbar=document.createElement("div");toolbar.className="menu-layout-toolbar";
    const note=document.createElement("span");note.className="menu-layout-note";
    note.textContent=lang()==="ru"?"Перетаскивайте пункты за значок из девяти точек.":"Drag items using the nine-dot handle.";
    const reset=makeButton(lang()==="ru"?"Сбросить порядок":"Reset order",lang()==="ru"?"Вернуть порядок по умолчанию":"Restore default order",()=>{state=copy();persist();renderAll();});
    toolbar.append(note,reset);root.append(toolbar);
    const layout=document.createElement("div");layout.className="menu-layout-groups";
    const moduleCard=document.createElement("section");moduleCard.className="menu-layout-group";
    const title=document.createElement("h2");title.textContent=lang()==="ru"?"Порядок модулей":"Module order";moduleCard.append(title);
    const home=document.createElement("div");home.className="menu-layout-row menu-layout-fixed";
    const homeName=document.createElement("strong");homeName.className="menu-layout-name";homeName.textContent=t("dashboard");
    const homeLock=document.createElement("span");homeLock.textContent="🔒";homeLock.title=lang()==="ru"?"Всегда первый пункт":"Always first";
    home.append(homeName,homeLock);moduleCard.append(home);
    state.modules.forEach((id,index)=>{
      const row=document.createElement("div");row.className="menu-layout-row";row.dataset.dragList="modules";row.dataset.dragIndex=String(index);
      const name=document.createElement("span");name.className="menu-layout-name";name.textContent=moduleName(id);
      row.append(name,makeHandle("modules",index,moduleName(id)));moduleCard.append(row);
    });
    const settings=document.createElement("div");settings.className="menu-layout-row menu-layout-fixed";
    const settingsName=document.createElement("strong");settingsName.className="menu-layout-name";settingsName.textContent=t("manager_settings");
    const settingsLock=document.createElement("span");settingsLock.textContent="🔒";settingsLock.title=lang()==="ru"?"Всегда последний пункт":"Always last";
    settings.append(settingsName,settingsLock);moduleCard.append(settings);layout.append(moduleCard);
    state.modules.forEach(id=>{
      const card=document.createElement("section");card.className="menu-layout-group";
      const heading=document.createElement("h2");heading.textContent=moduleName(id);card.append(heading);
      const list=state.extensions[id];
      list.forEach((href,index)=>{
        const row=document.createElement("div");row.className="menu-layout-row menu-layout-extension";
        row.dataset.dragList="extensions:"+id;row.dataset.dragIndex=String(index);
        const name=document.createElement("span");name.className="menu-layout-name";name.textContent=itemName(href);
        row.append(name,makeHandle("extensions:"+id,index,itemName(href)));card.append(row);
      });
      layout.append(card);
    });
    root.append(layout);
  }
  function buildNavigation(){
    const nav=document.querySelector("#x4-drawer nav"),select=document.getElementById("mobile-menu");
    if(!nav)return;
    const current=location.pathname;nav.replaceChildren();
    const home=document.createElement("a");home.href="/";home.dataset.i18n="dashboard";home.textContent=t("dashboard");
    if(current==="/"){home.className="selected";home.setAttribute("aria-current","page");}nav.append(home);
    state.modules.forEach(id=>{
      const group=document.createElement("div");group.className="nav-module";
      const heading=document.createElement("span");heading.className="nav-module-title";heading.textContent=moduleName(id);group.append(heading);
      state.extensions[id].forEach(href=>{
        const key=groups[id].items.find(x=>x[1]===href)?.[0];if(!key)return;
        const link=document.createElement("a");link.href=href;link.className="nav-extension";link.dataset.i18n=key;link.textContent=t(key);
        if(current===href){link.classList.add("selected");link.setAttribute("aria-current","page");}group.append(link);
      });
      nav.append(group);
    });
    const manager=document.createElement("a");manager.href="/manager-settings";manager.dataset.i18n="manager_settings";manager.textContent=t("manager_settings");
    if(current==="/manager-settings"){manager.className="selected";manager.setAttribute("aria-current","page");}nav.append(manager);
    if(select){
      select.replaceChildren();select.add(new Option(t("dashboard"),"/"));
      state.modules.forEach(id=>{
        const group=document.createElement("optgroup");group.label=moduleName(id);
        state.extensions[id].forEach(href=>{const key=groups[id].items.find(x=>x[1]===href)?.[0];if(key)group.append(new Option(t(key),href));});
        select.append(group);
      });
      select.add(new Option(t("manager_settings"),"/manager-settings"));select.value=current==="/index.html"?"/":current;
    }
  }
  function renderAll(){buildNavigation();settingsUI();}
  document.addEventListener("languageChanged",renderAll);
  document.addEventListener("DOMContentLoaded",renderAll);
  renderAll();
  const mobile=document.getElementById("mobile-menu");
  if(mobile)mobile.addEventListener("change",event=>{if(event.target.value)location.href=event.target.value;});
  window.X4MenuLayout={reset:()=>{state=copy();persist();renderAll();}};
})();