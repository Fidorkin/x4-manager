;(() => {
  const components=/*component-history*/;
  const labels=/*history-labels*/;
  const dialog=document.createElement("dialog");
  dialog.className="version-dialog";
  dialog.setAttribute("aria-labelledby","component-history-title");
  document.body.append(dialog);

  function text(tag,value,style){
    const node=document.createElement(tag);
    node.textContent=value;
    if(style)node.className=style;
    return node;
  }
  function show(el){
    const card=el.closest("[data-order-id]");
    const id=card?.dataset.orderId || document.querySelector(".page.active")?.dataset.view;
    const component=components[id];
    if(!component)return;
    const lang=document.documentElement.lang;
    const t=labels[lang]||labels.en;
    const title=card?.querySelector("h2")?.textContent ||
      document.querySelector('[data-page="'+id+'"] .nav-label')?.textContent || id;
    const head=text("div","","version-dialog-head");
    const heading=text("h2",title+" · "+t.versionHistory);
    heading.id="component-history-title";
    const close=text("button","×","icon-button");
    close.type="button";
    close.setAttribute("aria-label",t.closeVersionDialog);
    close.onclick=()=>dialog.close();
    head.append(heading,close);
    const body=text("div","","version-dialog-body");
    const entries=component.history.slice();
    if(!entries.some(entry=>entry.version===component.version))entries.unshift({version:component.version});
    for(const entry of entries){
      const section=document.createElement("section");
      const current=entry.version===component.version;
      section.append(text("h3","v"+entry.version+(current?" · "+t.currentVersion:"")));
      if(entry.date){
        const date=text("time",entry.date);
        date.dateTime=entry.date;
        const line=text("p",entry.dateKind==="migration"?t.migrationDate+" · ":"");
        line.append(date);
        section.append(line);
      }else section.append(text("p",t.noVersionDate));
      const note=typeof entry.notes==="string"?entry.notes:entry.notes?.[lang]||entry.notes?.en;
      if(typeof note==="string"&&note) section.append(text("p",note));
      body.append(section);
    }
    dialog.replaceChildren(head,body);
    if(!dialog.open)dialog.showModal();
    dialog.scrollTop=0;
  }
  dialog.addEventListener("click",event=>{if(event.target===dialog)dialog.close()});
  for(const el of document.querySelectorAll(".card-version,#module-version")){
    el.tabIndex=0;
    el.setAttribute("role","button");
    el.style.cursor="pointer";
    const id=el.closest("[data-order-id]")?.dataset.orderId;
    if(id&&components[id])el.textContent="v"+components[id].version;
    el.addEventListener("click",event=>{event.stopPropagation();show(el)});
    el.addEventListener("keydown",event=>{
      if(["Enter"," "].includes(event.key)){event.preventDefault();show(el)}
    });
  }
  document.addEventListener("x4-components-synced",event=>{
    for(const group of [event.detail.modules,event.detail.items]){
      for(const [key,item] of Object.entries(group||{})){
        if(Object.hasOwn(components,key)&&Array.isArray(item.history)){
          components[key]={version:item.version,history:item.history};
          if(key==="settings")components["settings-layout"]=components[key];
        }
      }
    }
  });
})();
