/* Demo menu architecture: Home and Manager Settings are fixed; other items are reorderable. */
(() => {
  const KEY = "x4_manager_menu_layout_v2";
  const groups = {
    development: {ru:"Помощь в разработке",en:"Help development",items:[["demo_send_diagnostics","/printer-report"]]},
    system: {ru:"Система",en:"System",items:[["Linux","/linux"],["Klipper","/klipper"],["Moonraker","/moonraker"],["Fluidd","/fluidd"],["firmware","/firmware"]]},
    equipment: {ru:"Оборудование",en:"Hardware",items:[["eMMC","/emmc"],["display","/display"],["demo_mainboard","/hardware"],["demo_cpu_ram","/cpu-ram"],["usb_devices","/usb"]]},
    diagnostics: {ru:"Диагностика",en:"Diagnostics",items:[["diagnostics","/diagnostics"],["demo_logs","/logs"],["demo_errors","/errors"]]},
    configuration: {ru:"Конфигурация",en:"Configuration",items:[["configuration","/configuration"],["demo_macros","/macros"],["demo_profiles","/profiles"],["local_packages","/packages"]]},
    maintenance: {ru:"Обслуживание",en:"Maintenance",items:[["maintenance","/maintenance"],["demo_backup","/backup"],["demo_restore","/restore"],["demo_cleanup","/cleanup"],["updates","/updates"]]},
    online: {ru:"Онлайн-сервисы",en:"Online services",items:[["printer_model","/settings"],["shops","/shops"],["announcements","/announcements"]]},
    help: {ru:"Справка",en:"Help",items:[["help","/help"],["contribute","/contribute"]]}
  };
  const helpInstalled=()=>localStorage.getItem("x4_demo_help_installed")==="true";
  const defaults = Object.keys(groups).filter(id=>id!=="help"||helpInstalled());
  const moduleUpdatePending=()=>localStorage.getItem("x4_demo_system_module_updated")!=="true";
  const moduleOnline=()=>localStorage.getItem("x4_demo_online")!=="false";
  window.X4DemoModulePending=()=>!helpInstalled()||moduleUpdatePending();
  const installedKey=()=> "x4_demo_installed_"+(localStorage.getItem("x4_demo_printer")||"none");
  window.X4DemoExtensionStatus=href=>{let installed=[];try{installed=JSON.parse(localStorage.getItem(installedKey())||"[]");}catch{}return installed.includes(href)?"none":({"/moonraker":"error","/emmc":"update","/errors":"update","/klipper":"update"})[href]||"none";};
  window.X4DemoMarkInstalled=hrefs=>{if(hrefs.includes("/module-system"))localStorage.setItem("x4_demo_system_module_updated","true");if(hrefs.includes("/help")&&!helpInstalled()){localStorage.setItem("x4_demo_help_installed","true");defaults.push("help");state.modules.push("help");state.extensions.help=groups.help.items.map(x=>x[1]);persist();renderAll();}try{const key=installedKey();localStorage.setItem(key,JSON.stringify([...new Set([...JSON.parse(localStorage.getItem(key)||"[]"),...hrefs])]));}catch{}document.dispatchEvent(new Event("demoUpdatesInstalled"));};
  document.addEventListener("demoUpdatesInstalled",()=>{buildNavigation();settingsUI();});
  function moduleStatus(row,id){
    let connected=false;try{connected=["x4-pro","x4-plus"].includes(localStorage.getItem("x4_demo_printer"));}catch{}
    const statuses=groups[id].items.map(x=>window.X4DemoExtensionStatus(x[1])).map(status=>!connected&&status==="update"?"none":status);
    try{if(localStorage.getItem("x4_demo_online")==="false"){for(let i=0;i<statuses.length;i++)if(statuses[i]==="update")statuses[i]="unknown";}}catch{}
    for(const status of ["error","update"]){
      if(!statuses.includes(status))continue;
      const icon=document.createElement("button");icon.type="button";icon.className="demo-module-status demo-card-status";icon.dataset.status=status;
      const message=status==="error"?(lang()==="ru"?"Расширение работает некорректно":"Extension is not working correctly"):(lang()==="ru"?"Доступны обновления":"Updates available");
      icon.setAttribute("aria-label",message);
      icon.innerHTML='<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.3 3.9 2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4m0 4h.01"/></svg>';
      const tip=document.createElement("span");tip.className="demo-card-status-tip";tip.setAttribute("role","tooltip");tip.textContent=message;icon.append(tip);
      icon.addEventListener("click",event=>{event.stopPropagation();if(status==="update"){window.X4DemoOpenUpdates?.(groups[id].items.filter(x=>window.X4DemoExtensionStatus(x[1])==="update").map(x=>({href:x[1],name:itemName(x[1])})));return;}const open=icon.classList.contains("is-open");document.querySelectorAll(".demo-card-status.is-open").forEach(b=>b.classList.remove("is-open"));icon.classList.toggle("is-open",!open);});
      row.append(icon);
    }
  }
  document.addEventListener("demoPrinterChanged",()=>buildNavigation());
  document.addEventListener("demoModeChanged",()=>{buildNavigation();settingsUI();});
  const lang = () => document.documentElement.lang === "ru" ? "ru" : "en";
  const t = key => typeof window.t === "function" ? window.t(key) : key;
  const copy = () => ({modules:defaults.slice(),extensions:Object.fromEntries(defaults.map(id=>[id,groups[id].items.map(x=>x[1])]))});
  function load(){
    const fallback=copy();
    try{
      const value=JSON.parse(localStorage.getItem(KEY));
      if(!value||!Array.isArray(value.modules))return fallback;
      const modules=[...new Set(value.modules.filter(id=>defaults.includes(id)))];
      defaults.forEach(id=>{if(!modules.includes(id)){if(id==="development")modules.unshift(id);else modules.push(id);}});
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
  let activeModule=null;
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
    const button=document.createElement("button");button.type="button";button.className="action-button";button.dataset.layoutControl="true";
    button.textContent=text;button.setAttribute("aria-label",aria);button.title=aria;
    button.addEventListener("click",handler);return button;
  }
  function makeHandle(listKey,index,label){
    const handle=document.createElement("button");
    handle.type="button";handle.className="menu-layout-drag-handle";handle.dataset.layoutControl="true";
    handle.addEventListener("click",event=>event.stopPropagation());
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
        document.removeEventListener("pointercancel",onCancel);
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
      const onCancel=()=>clear();
      document.addEventListener("pointermove",onMove);
      document.addEventListener("pointerup",onUp);
      document.addEventListener("pointercancel",onCancel);
    });
    return handle;
  }
  function legacySettingsUI(){
    const root=document.getElementById("menu-layout-manager");if(!root)return;
    root.replaceChildren();
    const toolbar=document.createElement("div");toolbar.className="menu-layout-toolbar";
    const note=document.createElement("span");note.className="menu-layout-note";
    note.textContent=lang()==="ru"?"Перетаскивайте пункты за значок из девяти точек.":"Drag items using the nine-dot handle.";
    const reset=makeButton(lang()==="ru"?"Сбросить порядок":"Reset order",lang()==="ru"?"Вернуть порядок по умолчанию":"Restore default order",()=>{state=copy();persist();renderAll();});
    toolbar.append(note,reset);root.append(toolbar);
    if(!helpInstalled()){
      const ru=lang()==="ru",online=localStorage.getItem("x4_demo_online")!=="false";
      const card=document.createElement("section");card.className="card demo-guide-card";
      const title=document.createElement("h2");title.textContent=ru?"Новые модули":"New modules";
      const name=document.createElement("p");name.textContent=online?(ru?"Доступен новый модуль: Справка":"New module available: Help"):(ru?"Недоступно в офлайн-режиме":"Unavailable in offline mode");if(online)name.style.color="#42b879";
      const desc=document.createElement("p");desc.textContent=ru?"Инструкции и помощь в разработке.":"Instructions and contribution to development.";
      const button=makeButton(ru?"Загрузить модуль":"Download module",ru?"Загрузить модуль Справка":"Download Help module",()=>window.X4DemoOpenUpdates?.([{href:"/help",name:moduleName("help"),newModule:true}]));
      button.disabled=!online;card.append(title,name);if(online)card.append(desc);card.append(button);root.append(card);
    }
    if(activeModule){
      const card=document.createElement("section");card.className="menu-layout-group";
      const heading=document.createElement("h2");heading.textContent=moduleName(activeModule);card.append(heading);
      const grid=document.createElement("div");grid.className="extension-card-grid";
      state.extensions[activeModule].forEach((href,index)=>{
        const row=document.createElement("section");row.className="menu-layout-row extension-preview-card";
        row.dataset.extensionHref=href;row.dataset.extensionStatus=window.X4DemoExtensionStatus(href);row.dataset.dragList="extensions:"+activeModule;row.dataset.dragIndex=String(index);
        const name=document.createElement("h3");name.className="menu-layout-name";name.textContent=itemName(href);
        const head=document.createElement("div");head.className="extension-preview-heading";const gear=document.createElement("button");gear.type="button";gear.className="menu-module-gear extension-card-gear";gear.dataset.layoutControl="true";gear.title=lang()==="ru"?"Настройки карточки":"Card settings";gear.setAttribute("aria-label",gear.title);gear.append(window.X4Navigation.icon("settings"));gear.setAttribute("aria-expanded","false");gear.addEventListener("click",()=>{const existing=row.querySelector(".extension-card-settings");if(existing){existing.remove();gear.setAttribute("aria-expanded","false");return;}const panel=document.createElement("div");panel.className="extension-card-settings";panel.textContent=lang()==="ru"?"Настройки расширения пока не добавлены.":"Extension settings are not available yet.";row.append(panel);gear.setAttribute("aria-expanded","true");});head.append(name,gear,makeHandle("extensions:"+activeModule,index,itemName(href)));row.append(head);grid.append(row);
      });
      card.append(grid);root.append(card);
    }else{
      const hint=document.createElement("p");hint.className="menu-layout-note";
      hint.textContent=lang()==="ru"?"Нажмите шестерёнку напротив модуля в меню.":"Select the gear next to a module in the menu.";root.append(hint);
    }

  }
  function settingsUI(){
    const root=document.getElementById("menu-layout-manager");if(!root)return;
    const ru=lang()==="ru",online=moduleOnline();
    root.replaceChildren();
    const board=document.createElement("div");board.className="demo-module-catalog";
    const entries=[{pending:!helpInstalled(),href:"/help",name:moduleName("help"),fresh:true},{pending:moduleUpdatePending(),href:"/module-system",name:moduleName("system"),fresh:false}];
    for(const item of entries.filter(x=>x.pending)){
      const card=document.createElement("section");card.className="card demo-module-catalog-card";
      const head=document.createElement("div");head.className="demo-module-catalog-heading";
      const title=document.createElement("h2");title.textContent=item.name;
      const status=document.createElement("span");status.className="demo-module-catalog-status";status.style.color=online?"#42b879":"#929ba5";status.textContent="⚠";
      head.append(title,status);
      const content=document.createElement("div");content.className="card-content";
      const label=document.createElement("p");label.textContent=!online?(ru?"Недоступно в офлайн-режиме":"Unavailable in offline mode"):item.fresh?(ru?"Доступен новый модуль":"New module available"):(ru?"Доступно обновление модуля":"Module update available");
      const desc=document.createElement("p");desc.textContent=item.fresh?(ru?"Инструкции и помощь в разработке.":"Instructions and contribution to development."):(ru?"Демонстрационное обновление модуля Система.":"Demonstration update for the System module.");
      const controls=document.createElement("div");controls.className="demo-module-catalog-actions";
      if(online&&window.X4DemoOpenUpdates){window.X4DemoOpenUpdates([{href:item.href,name:item.name,newModule:item.fresh}],controls);for(const button of controls.querySelectorAll("button"))button.dataset.layoutControl="true";}
      else {const button=makeButton(ru?"Загрузить":"Download","Download",()=>{});button.disabled=true;controls.append(button);}
      content.append(label,desc,controls);card.append(head,content);board.append(card);
    }
    root.append(board);
    if(activeModule){const catalog=board;legacySettingsUI();for(const child of [...root.children])if(!child.classList.contains("menu-layout-group"))child.remove();root.prepend(catalog);}
  }
  window.X4DemoRefreshModuleCatalog=settingsUI;
  function decorate(link,icon){
    const label=document.createElement("span");label.className="nav-label";label.textContent=link.textContent;
    if(link.dataset.i18n){label.dataset.i18n=link.dataset.i18n;delete link.dataset.i18n;}
    link.title=label.textContent;link.setAttribute("aria-label",label.textContent);
    link.replaceChildren(window.X4Navigation.icon(icon),label);
  }
  function buildNavigation(){
    const nav=document.querySelector("#x4-drawer nav"),select=document.getElementById("mobile-menu");
    if(!nav)return;
    const current=location.pathname;const existingCollapse=document.getElementById("demo-sidebar-toggle");nav.replaceChildren();
    const originalToggle=document.getElementById("nav-toggle");
    let collapse=existingCollapse;
    if(!collapse&&originalToggle){
      collapse=document.createElement("button");collapse.id="demo-sidebar-toggle";collapse.type="button";collapse.className="demo-sidebar-toggle";
      const label=document.createElement("span");label.className="nav-label";collapse.append(window.X4Navigation.icon("menu"),label);nav.prepend(collapse);
      const sync=()=>{const collapsed=document.body.classList.contains("nav-collapsed"),ru=lang()==="ru";label.textContent=ru?(collapsed?"Развернуть":"Свернуть"):(collapsed?"Expand":"Collapse");collapse.title=label.textContent;collapse.setAttribute("aria-label",label.textContent);collapse.setAttribute("aria-expanded",String(!collapsed));};
      collapse.onclick=()=>{originalToggle.click();sync();};
      new MutationObserver(sync).observe(document.body,{attributes:true,attributeFilter:["class"]});document.addEventListener("languageChanged",sync);sync();
    }
    if(collapse)nav.prepend(collapse);
    const home=document.createElement("a");home.href="/";home.dataset.i18n="dashboard";home.textContent=t("dashboard");
    if(current==="/"){home.className="selected";home.setAttribute("aria-current","page");}decorate(home,"home");const homeRow=document.createElement("div");homeRow.className="nav-module menu-layout-row demo-home-nav";homeRow.append(home);nav.append(homeRow);
    const editing=current.replace(/\/$/,"")==="/manager-settings";
    nav.classList.toggle("menu-editing",editing);
    state.modules.forEach((id,index)=>{
      const row=document.createElement("div");row.className="nav-module menu-layout-row";
      row.dataset.dragList="modules";row.dataset.dragIndex=String(index);
      const href=groups[id].items[0][1];
      const link=document.createElement("a");link.href=href;link.textContent=moduleName(id);
      if(groups[id].items.some(x=>x[1]===current)){link.classList.add("selected");link.setAttribute("aria-current","page");}
      decorate(link,({development:"help",system:"config",equipment:"hardware",diagnostics:"diagnostics",configuration:"config",maintenance:"maintenance",online:"shops",help:"help"})[id]);row.append(link);moduleStatus(row,id);
      if(editing){
        const gear=document.createElement("button");gear.type="button";gear.className="menu-module-gear";
        gear.append(window.X4Navigation.icon("settings"));
        gear.title=(lang()==="ru"?"Настроить: ":"Configure: ")+moduleName(id);
        gear.setAttribute("aria-label",gear.title);gear.setAttribute("aria-expanded",String(activeModule===id));
        gear.addEventListener("click",event=>{event.stopPropagation();activeModule=activeModule===id?null:id;renderAll();if(matchMedia("(max-width:760px)").matches&&document.body.classList.contains("nav-open"))document.getElementById("nav-toggle")?.click();});
        row.append(gear,makeHandle("modules",index,moduleName(id)));
      }
      nav.append(row);

    });
    const manager=document.createElement("a");manager.href="/manager-settings";manager.dataset.i18n="manager_settings";manager.textContent=t("manager_settings");
    if(current==="/manager-settings"){manager.className="selected";manager.setAttribute("aria-current","page");}decorate(manager,"settings");const managerRow=document.createElement("div");managerRow.className="nav-module menu-layout-row";managerRow.append(manager);if(moduleOnline()&&window.X4DemoModulePending()){const status=document.createElement("button");status.type="button";status.className="demo-module-status demo-card-status";status.dataset.status="update";status.innerHTML='<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.3 3.9 2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4m0 4h.01"/></svg>';const tip=document.createElement("span");tip.className="demo-card-status-tip";tip.textContent=lang()==="ru"?(!helpInstalled()?"Доступен новый модуль":"Доступны обновления модулей"):(!helpInstalled()?"New module available":"Module updates available");status.append(tip);status.setAttribute("aria-label",tip.textContent);status.onclick=()=>{location.href="/manager-settings";};managerRow.append(status);}nav.append(managerRow);
    if(select){
      select.replaceChildren();select.add(new Option(t("dashboard"),"/"));
      state.modules.forEach(id=>select.add(new Option(moduleName(id),groups[id].items[0][1])));
      select.add(new Option(t("manager_settings"),"/manager-settings"));select.value=current==="/index.html"?"/":(defaults.find(id=>groups[id].items.some(x=>x[1]===current)) ? groups[defaults.find(id=>groups[id].items.some(x=>x[1]===current))].items[0][1] : current);
    }
  }
  window.X4DemoModule=()=>{const id=defaults.find(id=>groups[id].items.some(x=>x[1]===location.pathname));return id?{name:moduleName(id),items:state.extensions[id].map(href=>({href,name:itemName(href)}))}:null;};
  function renderAll(){
    buildNavigation();settingsUI();
    const editing=location.pathname.replace(/\/$/,"")==="/manager-settings";
    document.body.classList.toggle("demo-menu-editing",editing);
    const title=document.getElementById("nav-current");
    if(title)title.textContent=document.querySelector("#x4-drawer nav [aria-current=page] .nav-label")?.textContent||"";
    const main=document.querySelector("main");
    document.getElementById("demo-module-tabs")?.remove();
    const id=defaults.find(id=>groups[id].items.some(x=>x[1]===location.pathname));
    if(id)document.dispatchEvent(new CustomEvent("demoModuleCards",{detail:{name:moduleName(id),items:state.extensions[id].map(href=>({href,name:itemName(href)}))}}));
  }
  let removed=false;try{removed=localStorage.getItem("x4_demo_uninstalled")==="true";}catch{}
  if(removed){
    const renderRemoved=()=>{const ru=lang()==="ru";document.body.replaceChildren();document.body.className="demo-removed";const reset=document.createElement("button");reset.type="button";reset.className="demo-removed-reset";reset.textContent=ru?"Перезапустить демо":"Restart demo";reset.onclick=async()=>{try{localStorage.clear();sessionStorage.clear();if("caches" in window){for(const key of await caches.keys())await caches.delete(key);}}finally{location.replace("/");}};const main=document.createElement("main");const title=document.createElement("h1"),message=document.createElement("p");title.textContent=ru?"Страница не найдена":"This page could not be found";message.textContent="HTTP ERROR 404";main.append(title,message);document.body.append(reset,main);};renderRemoved();document.addEventListener("languageChanged",renderRemoved);return;
  }
  const bar=document.querySelector(".nav-compact-bar");
  if(bar){const brand=document.createElement("a");brand.className="demo-brand";brand.href="/";brand.textContent="X4 Manager ";const suffix=document.createElement("small");suffix.className="demo-brand-suffix";suffix.textContent="demo";brand.append(suffix);bar.insertBefore(brand,document.getElementById("nav-current"));}
  if(bar){
    const button=document.createElement("button");button.type="button";button.className="mode-switch demo-printer-switch";
    const dialog=document.createElement("dialog");dialog.className="mode-dialog";dialog.setAttribute("aria-labelledby","demo-printer-title");
    const heading=document.createElement("h2");heading.id="demo-printer-title";
    const note=document.createElement("p"),select=document.createElement("select");select.id="demo-printer-select";
    const actions=document.createElement("div");actions.className="mode-dialog-actions";
    const cancel=document.createElement("button"),apply=document.createElement("button");
    for(const b of [cancel,apply]){b.type="button";b.className="action-button";}
    actions.append(cancel,apply);dialog.append(heading,note,select,actions);document.body.append(dialog);
    let selected="";try{selected=localStorage.getItem("x4_demo_printer")||"";}catch{}
    const models={"":"", "x4-pro":"Sidewinder X4 Pro","x4-plus":"Sidewinder X4 Plus"};
    if(!Object.hasOwn(models,selected))selected="";
    function paintPrinter(){
      const ru=lang()==="ru";
      button.textContent=selected?models[selected]:(ru?"Не подключён":"Disconnected");
      button.dataset.mode=selected?"online":"offline";button.title=ru?"Выбрать принтер":"Select printer";
      heading.textContent=button.title;note.textContent=ru?"Демо: выбор модели без реального подключения.":"Demo: select a model without a real connection.";
      cancel.textContent=ru?"Отмена":"Cancel";apply.textContent=ru?"Выбрать":"Select";
      select.replaceChildren(...Object.entries(models).map(([id,name])=>new Option(name||(ru?"Не подключён":"Disconnected"),id)));select.value=selected;
    }
    button.onclick=()=>{paintPrinter();dialog.showModal();};
    cancel.onclick=()=>dialog.close();
    apply.onclick=()=>{selected=select.value;try{localStorage.setItem("x4_demo_printer",selected);}catch{}paintPrinter();dialog.close();document.dispatchEvent(new Event("demoPrinterChanged"));};
    bar.querySelector(".demo-brand")?.after(button);
    document.addEventListener("languageChanged",paintPrinter);paintPrinter();
  }
  if(bar){
    const reset=document.createElement("button");reset.type="button";reset.className="demo-reset-data";
    const dialog=document.createElement("dialog");dialog.className="mode-dialog";
    const title=document.createElement("h2"),note=document.createElement("p"),actions=document.createElement("div");actions.className="mode-dialog-actions";
    const cancel=document.createElement("button"),apply=document.createElement("button");
    for(const b of [cancel,apply]){b.type="button";b.className="action-button";}
    actions.append(cancel,apply);dialog.append(title,note,actions);document.body.append(dialog);
    function paintReset(){const ru=lang()==="ru";reset.textContent=ru?"Перезапустить демо":"Restart demo";reset.title=ru?"Очистить кэш и настройки демо":"Clear demo cache and preferences";title.textContent=reset.textContent;note.textContent=ru?"Все сохранённые настройки демосайта будут сброшены.":"All saved demo preferences will be reset.";cancel.textContent=ru?"Отмена":"Cancel";apply.textContent=ru?"Сбросить":"Reset";}
    reset.onclick=()=>{paintReset();dialog.showModal();};cancel.onclick=()=>dialog.close();
    apply.onclick=async()=>{apply.disabled=true;try{localStorage.clear();sessionStorage.clear();if("caches" in window){for(const key of await caches.keys())await caches.delete(key);}}finally{location.replace("/");}};
    bar.querySelector(".demo-printer-switch")?.after(reset);document.addEventListener("languageChanged",paintReset);paintReset();
  }
  const welcome=document.createElement("dialog");welcome.className="mode-dialog demo-welcome";welcome.setAttribute("aria-labelledby","demo-welcome-title");
  const welcomeTitle=document.createElement("h2");welcomeTitle.id="demo-welcome-title";welcomeTitle.textContent="X4 Manager demo";
  const loginLabel=document.createElement("label"),passwordLabel=document.createElement("label"),login=document.createElement("input"),password=document.createElement("input");
  login.type="text";password.type="password";login.disabled=password.disabled=true;login.autocomplete="off";password.autocomplete="off";
  login.value="demouser@demomail.com";password.value="Demo_Password!";
  const passwordRow=document.createElement("div");passwordRow.className="demo-password-row";
  const eye=document.createElement("button");eye.type="button";eye.className="demo-password-eye";eye.setAttribute("aria-pressed","false");
  function paintEye(){const visible=password.type==="text";eye.innerHTML=visible?'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M3 3l18 18M10 10a3 3 0 0 0 4 4M9 5c1-.4 2-.5 3-.5 6 0 10 7.5 10 7.5a18 18 0 0 1-3 4M6 6a20 20 0 0 0-4 6s4 7.5 10 7.5c2 0 4-1 5-2"/></svg>':'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M2 12s4-7.5 10-7.5S22 12 22 12s-4 7.5-10 7.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>';eye.setAttribute("aria-pressed",String(visible));eye.title=lang()==="ru"?(visible?"Скрыть пароль":"Показать пароль"):(visible?"Hide password":"Show password");eye.setAttribute("aria-label",eye.title);}
  eye.onclick=()=>{password.type=password.type==="password"?"text":"password";paintEye();};
  passwordRow.append(password,eye);loginLabel.append(login);passwordLabel.append(passwordRow);
  const loginText=document.createElement("span"),passwordText=document.createElement("span");loginLabel.prepend(loginText);passwordLabel.prepend(passwordText);
  const signIn=document.createElement("button"),register=document.createElement("button"),guest=document.createElement("button");
  for(const b of [signIn,register,guest]){b.type="button";b.className="action-button";}
  signIn.disabled=false;register.disabled=true;
  const welcomeLanguages=document.createElement("div");welcomeLanguages.className="language-switch demo-welcome-languages";
  for(const code of ["ru","en"]){const b=document.createElement("button");b.type="button";b.dataset.lang=code;b.textContent=code.toUpperCase();welcomeLanguages.append(b);}
  welcome.append(welcomeTitle,loginLabel,passwordLabel,signIn,guest,register,welcomeLanguages);document.body.append(welcome);
  function paintWelcome(){const ru=lang()==="ru";loginText.textContent=ru?"Логин":"Login";passwordText.textContent=ru?"Пароль":"Password";paintEye();signIn.textContent=ru?"Войти (демо)":"Sign in (demo)";register.textContent=ru?"Зарегистрироваться":"Register";guest.textContent=ru?"Продолжить без регистрации":"Continue as guest";}
  function dismissWelcome(){try{sessionStorage.setItem("x4_demo_guest","true");}catch{}welcome.close();}
  const accountButton=document.createElement("button");accountButton.type="button";accountButton.className="demo-account-button";accountButton.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/></svg>';
  const account=document.createElement("dialog");account.className="mode-dialog demo-account-dialog";
  const accountTitle=document.createElement("h2"),accountEmail=document.createElement("p"),accountNote=document.createElement("p"),logout=document.createElement("button"),closeAccount=document.createElement("button");
  const accountActions=document.createElement("div");accountActions.className="mode-dialog-actions";
  for(const b of [logout,closeAccount]){b.type="button";b.className="action-button";}
  accountEmail.textContent="demouser@demomail.com";accountActions.append(logout,closeAccount);account.append(accountTitle,accountEmail,accountNote,accountActions);document.body.append(account);
  let signedIn=false;try{signedIn=sessionStorage.getItem("x4_demo_signed_in")==="true";}catch{}
  function paintAccount(){const ru=lang()==="ru";accountButton.hidden=!signedIn;accountButton.title=ru?"Настройки аккаунта":"Account settings";accountButton.setAttribute("aria-label",accountButton.title);accountTitle.textContent=accountButton.title;accountNote.textContent=ru?"Демонстрационный аккаунт.":"Demo account.";logout.textContent=ru?"Выйти":"Sign out";closeAccount.textContent=ru?"Закрыть":"Close";}
  bar?.querySelector("#mode-switch")?.after(accountButton);if(bar&&!accountButton.isConnected)bar.append(accountButton);
  accountButton.onclick=()=>{paintAccount();account.showModal();};closeAccount.onclick=()=>account.close();
  logout.onclick=()=>{signedIn=false;try{sessionStorage.removeItem("x4_demo_signed_in");sessionStorage.removeItem("x4_demo_guest");}catch{}account.close();paintAccount();password.type="password";paintEye();welcome.showModal();};
  signIn.onclick=()=>{signedIn=true;try{sessionStorage.setItem("x4_demo_signed_in","true");}catch{}paintAccount();dismissWelcome();};
  guest.onclick=()=>{signedIn=false;try{sessionStorage.removeItem("x4_demo_signed_in");}catch{}paintAccount();dismissWelcome();};
  document.addEventListener("languageChanged",paintAccount);paintAccount();welcome.addEventListener("cancel",e=>e.preventDefault());
  document.addEventListener("languageChanged",paintWelcome);paintWelcome();
  try{if(sessionStorage.getItem("x4_demo_guest")!=="true")welcome.showModal();}catch{welcome.showModal();}
  const language=document.querySelector("#x4-drawer .language-switch")||document.querySelector(".language-switch:not(.demo-welcome-languages)");
  const navigation=document.querySelector("#x4-drawer nav");
  if(language&&navigation)navigation.after(language);
  const drawer=document.getElementById("x4-drawer");
  if(drawer){
    const footer=document.createElement("div");footer.className="demo-drawer-footer";
    const remove=document.createElement("button");remove.type="button";remove.className="demo-uninstall-button";
    const removeIcon=document.createElement("span");removeIcon.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7M14 10v7"/></svg>';
    const removeText=document.createElement("span");removeText.className="demo-uninstall-label";remove.append(removeIcon,removeText);
    const version=document.createElement("div");version.className="demo-core-version";
    const warning=document.createElement("dialog");warning.className="mode-dialog";
    const heading=document.createElement("h2"),message=document.createElement("p"),note=document.createElement("p"),actions=document.createElement("div"),cancel=document.createElement("button"),confirm=document.createElement("button");
    actions.className="mode-dialog-actions";cancel.type=confirm.type="button";cancel.className="action-button";confirm.className="action-button demo-uninstall-confirm";confirm.disabled=false;
    actions.append(cancel,confirm);warning.append(heading,message,note,actions);document.body.append(warning);
    function paintUninstall(){const ru=lang()==="ru";removeText.textContent=ru?"Удалить X4 Manager":"Uninstall X4 Manager";remove.title=ru?"Полное удаление X4 Manager с принтера":"Completely uninstall X4 Manager from the printer";remove.setAttribute("aria-label",remove.title);version.textContent=(ru?"Ядро ":"Core ")+(document.body.dataset.managerVersion||"—");version.title=version.textContent;heading.textContent=remove.title;message.textContent=ru?"Внимание! X4 Manager и его настройки будут удалены с принтера. Это действие нельзя отменить.":"Warning! X4 Manager and its settings will be removed from the printer. This action cannot be undone.";note.textContent=ru?"В демоверсии удаление имитируется.":"Uninstallation is simulated in the demo.";cancel.textContent=ru?"Отмена":"Cancel";confirm.textContent=ru?"Удалить":"Uninstall";}
    remove.onclick=()=>{paintUninstall();warning.showModal();};cancel.onclick=()=>warning.close();confirm.onclick=()=>{try{localStorage.setItem("x4_demo_uninstalled","true");}catch{}location.reload();};
    footer.append(remove,version);drawer.append(footer);document.addEventListener("languageChanged",paintUninstall);paintUninstall();
  }

  const theme=document.querySelector(".theme-switch"),mode=document.getElementById("mode-switch");if(theme&&mode){theme.classList.add("demo-top-theme");mode.before(theme);
    const paintThemeIcon=()=>{const light=document.documentElement.dataset.theme==="light",ru=lang()==="ru";const label=light?(ru?"Тёмная тема":"Dark theme"):(ru?"Светлая тема":"Light theme");theme.title=label;theme.setAttribute("aria-label",label);const svg='<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+(light?'<path d="M20.9 13.3A9 9 0 0 1 10.7 3.1 9 9 0 1 0 20.9 13.3Z"/>':'<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>')+'</svg>';if(theme.innerHTML!==svg)theme.innerHTML=svg;};theme.addEventListener("click",paintThemeIcon);document.addEventListener("languageChanged",paintThemeIcon);paintThemeIcon();}
  try{if(!localStorage.getItem("x4_manager_nav")){localStorage.setItem("x4_manager_nav","collapsed");document.body.classList.add("nav-collapsed");}}catch{}

  document.addEventListener("languageChanged",renderAll);
  document.addEventListener("DOMContentLoaded",renderAll);
  renderAll();
  const mobile=document.getElementById("mobile-menu");
  if(mobile)mobile.addEventListener("change",event=>{if(event.target.value)location.href=event.target.value;});
  window.X4MenuLayout={reset:()=>{state=copy();persist();renderAll();}};
})();