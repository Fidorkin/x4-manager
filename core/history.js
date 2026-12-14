;(() => {
  const history=/*component-history*/;
  const selector=".card-version,#module-version";
  const dialog=document.createElement("dialog");
  dialog.className="version-dialog";
  document.body.append(dialog);
  function open(el){
    const id=el.closest("[data-order-id]")?.dataset.orderId || document.querySelector(".page.active")?.dataset.view;
    if(!history[id])return;
    const lang=document.documentElement.lang;
    const heading=document.createElement("h2");
    heading.textContent=el.closest(".card")?.querySelector("h2")?.textContent || document.querySelector('[data-page="'+id+'"] .nav-label')?.textContent || id;
    const close=document.createElement("button");
    close.textContent=lang==="ru"?"Закрыть":"Close";
    close.onclick=()=>dialog.close();
    dialog.replaceChildren(heading);
    for(const entry of history[id]){
      const row=document.createElement("p");
      row.textContent=[entry.version,entry.date,entry.notes?.[lang] || entry.notes?.en].filter(Boolean).join(" · ");
      dialog.append(row);
    }
    dialog.append(close);
    dialog.showModal();
  }
  for(const el of document.querySelectorAll(selector)){
    el.tabIndex=0;
    el.setAttribute("role","button");
    el.style.cursor="pointer";
    el.addEventListener("click",event=>{event.stopPropagation();open(el)});
    el.addEventListener("keydown",event=>{
      if(["Enter"," "].includes(event.key)){event.preventDefault();open(el)}
    });
  }
})();
