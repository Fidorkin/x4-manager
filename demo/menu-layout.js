/* Demo menu architecture: fixed Home and Manager Settings, reorderable modules/extensions. */
(() => {
  const KEY = "x4_manager_menu_layout_v1";
  const groups = {
    equipment: {ru:"Оборудование",en:"Hardware",items:[
      ["hardware","/hardware"],["firmware","/firmware"],["display","/display"]
    ]},
    diagnostics: {ru:"Диагностика",en:"Diagnostics",items:[["diagnostics","/diagnostics"]]},
    configuration: {ru:"Конфигурация",en:"Configuration",items:[
      ["configuration","/configuration"],["local_packages","/packages"]
    ]},
    maintenance: {ru:"Обслуживание",en:"Maintenance",items:[
      ["maintenance","/maintenance"],["updates","/updates"]
    ]},
    online: {ru:"Онлайн-сервисы",en:"Online services",items:[
      ["printer_model","/settings"],["shops","/shops"],["announcements","/announcements"]
    ]},
    help: {ru:"Справка",en:"Help",items:[["help","/help"],["contribute","/contribute"]]}
  };
  const defaults = Object.keys(groups);
  const t = key => typeof window.t === "function" ? window.t(key) : key;
  const lang = () => document.documentElement.lang === "ru" ? "ru" : "en";
  const label = (key) => t(key);
  const copy = () => ({
    modules: defaults.slice(),
    extensions: Object.fromEntries(defaults.map(id => [id, groups[id].items.map(x=>x[1])]))
  });
  function load() {
    const fallback=copy();
    try {
      const value=JSON.parse(localStorage.getItem(KEY));
      if(!value || !Array.isArray(value.modules)) return fallback;
      const validModules=value.modules.filter(id=>defaults.includes(id));
      const modules=[...new Set(validModules)];
      defaults.forEach(id=>{if(!modules.includes(id))modules.push(id);});
      const extensions={};
      for(const id of defaults){
        const valid=(Array.isArray(value.extensions?.[id])?value.extensions[id]:[])
          .filter(href=>groups[id].items.some(item=>item[1]===href));
        extensions[id]=[...new Set(valid)];
        groups[id].items.forEach(item=>{if(!extensions[id].includes(item[1]))extensions[id].push(item[1]);});
      }
      return {modules,extensions};
    } catch { return fallback; }
  }
  let state=load();
  const hrefToGroup=new Map();
  for(const [id,g] of Object.entries(groups))for(const item of g.items)hrefToGroup.set(item[1],id);
  function nameFor(href){
    for(const g of Object.values(groups)){
      const item=g.items.find(x=>x[1]===href);
      if(item)return label(item[0]);
    }
    return href;
  }
  function moduleName(id){return groups[id][lang()];}
  function persist(){
    try{localStorage.setItem(KEY,JSON.stringify(state));}catch{}
    const status=document.getElementById("menu-layout-status");
    if(status)status.textContent=lang()==="ru"?"Порядок меню сохранён на этом устройстве.":"Menu order saved on this device.";
  }
  function move(list,index,delta){
    const next=index+delta;
    if(next<0||next>=list.length)return;
    [list[index],list[next]]=[list[next],list[index]];
    persist();renderAll();
  }
  function button(text,aria,disabled,fn){
    const b=document.createElement("button");
    b.type="button";b.className="action-button";b.textContent=text;
    b.setAttribute("aria-label",aria);b.title=aria;b.disabled=disabled;
    b.dataset.layoutControl="true";b.addEventListener("click",fn);return b;
  }
  function actionButtons(list,index,labelText){
    const wrap=document.createElement("div");wrap.className="menu-layout-actions";
    wrap.append(button("↑",(lang()==="ru"?"Переместить выше: ":"Move up: ")+labelText,index===0,()=>move(list,index,-1)));
    wrap.append(button("↓",(lang()==="ru"?"Переместить ниже: ":"Move down: ")+labelText,index===list.length-1,()=>move(list,index,1)));
    return wrap;
  }
  function bindDropRow(row,list,item){
    row.addEventListener("dragover",e=>{
      if(!window.__x4MenuDrag||window.__x4MenuDrag.list!==list)return;
      e.preventDefault();e.dataTransfer.dropEffect="move";
      document.querySelectorAll(".menu-layout-row.drag-over").forEach(x=>x.classList.remove("drag-over"));
      row.classList.add("drag-over");
    });
    row.addEventListener("drop",e=>{
      if(!window.__x4MenuDrag||window.__x4MenuDrag.list!==list)return;
      e.preventDefault();
      const from=list.indexOf(window.__x4MenuDrag.item),to=list.indexOf(item);
      row.classList.remove("drag-over");moveTo(list,from,to);window.__x4MenuDrag=null;
    });
  }
  function settingsUI(){
    const root=document.getElementById("menu-layout-manager");if(!root)return;
    root.replaceChildren();
    const toolbar=document.createElement("div");toolbar.className="menu-layout-toolbar";
    const note=document.createElement("span");note.className="menu-layout-note";
    note.textContent=lang()==="ru"?"Изменения применяются сразу. Удаление модулей и расширений не предусмотрено.":"Changes apply immediately. Modules and extensions cannot be removed.";
    const reset=button(lang()==="ru"?"Сбросить порядок":"Reset order",lang()==="ru"?"Вернуть порядок по умолчанию":"Restore default order",false,()=>{
      state=copy();persist();renderAll();
    });
    toolbar.append(note,reset);root.append(toolbar);
    const fixed=document.createElement("div");fixed.className="menu-layout-groups";
    const moduleCard=document.createElement("section");moduleCard.className="menu-layout-group";
    const title=document.createElement("h2");title.textContent=lang()==="ru"?"Порядок модулей":"Module order";moduleCard.append(title);
    const home=document.createElement("div");home.className="menu-layout-row menu-layout-fixed";
    const homeName=document.createElement("strong");homeName.className="menu-layout-name";homeName.textContent=label("dashboard");
    const homeLock=document.createElement("span");homeLock.textContent="🔒";homeLock.title=lang()==="ru"?"Всегда первый пункт":"Always first";
    home.append(homeName,homeLock);moduleCard.append(home);
    state.modules.forEach((id,index)=>{
      const row=document.createElement("div");row.className="menu-layout-row";
      const name=document.createElement("span");name.className="menu-layout-name";name.textContent=moduleName(id);
      row.append(name,actionButtons(state.modules,index,moduleName(id)));moduleCard.append(row);
    });
    const settings=document.createElement("div");settings.className="menu-layout-row menu-layout-fixed";
    const settingsName=document.createElement("strong");settingsName.className="menu-layout-name";settingsName.textContent=label("manager_settings");
    const settingsLock=document.createElement("span");settingsLock.textContent="🔒";settingsLock.title=lang()==="ru"?"Всегда последний пункт":"Always last";
    settings.append(settingsName,settingsLock);moduleCard.append(settings);
    fixed.append(moduleCard);
    for(const id of state.modules){
      const card=document.createElement("section");card.className="menu-layout-group";
      const h=document.createElement("h2");h.textContent=(lang()==="ru"?"Расширения: ":"Extensions: ")+moduleName(id);card.append(h);
      const list=state.extensions[id];
      list.forEach((href,index)=>{
        const row=document.createElement("div");row.className="menu-layout-row menu-layout-extension";
        const name=document.createElement("span");name.className="menu-layout-name";name.textContent=nameFor(href);
        row.append(name,actionButtons(list,index,name.textContent));card.append(row);
      });
      fixed.append(card);
    }
    root.append(fixed);
  }
  function buildNavigation(){
    const nav=document.querySelector("#x4-drawer nav");
    const select=document.getElementById("mobile-menu");
    if(!nav)return;
    const current=location.pathname;
    nav.replaceChildren();
    const home=document.createElement("a");home.href="/";home.dataset.i18n="dashboard";home.textContent=label("dashboard");
    if(current==="/"){home.className="selected";home.setAttribute("aria-current","page");}
    nav.append(home);
    for(const id of state.modules){
      const group=document.createElement("div");group.className="nav-module";
      const heading=document.createElement("span");heading.className="nav-module-title";heading.textContent=moduleName(id);group.append(heading);
      for(const href of state.extensions[id]){
        const key=groups[id].items.find(x=>x[1]===href)?.[0];if(!key)continue;
        const a=document.createElement("a");a.href=href;a.className="nav-extension";a.dataset.i18n=key;a.textContent=label(key);
        if(current===href){a.classList.add("selected");a.setAttribute("aria-current","page");}
        group.append(a);
      }
      nav.append(group);
    }
    const manager=document.createElement("a");manager.href="/manager-settings";manager.dataset.i18n="manager_settings";manager.textContent=label("manager_settings");
    if(current==="/manager-settings"){manager.className="selected";manager.setAttribute("aria-current","page");}
    nav.append(manager);
    if(select){
      select.replaceChildren();
      const homeOpt=new Option(label("dashboard"),"/");select.add(homeOpt);
      for(const id of state.modules){
        const optgroup=document.createElement("optgroup");optgroup.label=moduleName(id);
        for(const href of state.extensions[id]){
          const key=groups[id].items.find(x=>x[1]===href)?.[0];if(!key)continue;
          optgroup.append(new Option(label(key),href));
        }
        select.append(optgroup);
      }
      select.add(new Option(label("manager_settings"),"/manager-settings"));
      select.value=current==="/index.html"?"/":current;
    }
  }
  function renderAll(){buildNavigation();settingsUI();}
  document.addEventListener("languageChanged",renderAll);
  document.addEventListener("DOMContentLoaded",renderAll);
  renderAll();
  if(document.getElementById("mobile-menu")){
    document.getElementById("mobile-menu").addEventListener("change",e=>{if(e.target.value)location.href=e.target.value;});
  }
  window.X4MenuLayout={reset:()=>{state=copy();persist();renderAll();}};
})()    const row=handle.closest(".menu-layout-row");
;