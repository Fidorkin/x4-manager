;(() => {
  const panel=document.querySelector("[data-settings-trash]");
  if(!panel)return;
  let rows=null;
  const tr=(ru,en)=>document.documentElement.lang==="ru"?ru:en;
  const el=(tag,text)=>Object.assign(document.createElement(tag),{textContent:text});
  function paint(){
    panel.replaceChildren(el("p",tr("Удаление пока недоступно.","Deletion is not available yet.")));
    if(rows===null)panel.append(el("p",tr("Список недоступен.","List unavailable.")));
    else if(!rows.length)panel.append(el("p",tr("Корзина пуста.","Trash is empty.")));
    else for(const row of rows)panel.append(el("p",row.id));
  }
  async function load(){try{const res=await fetch("/api/components",{method:"POST",headers:{"X-X4-Action":"list","Content-Type":"application/json"},body:"{}"});if(!res.ok)throw Error();const result=await res.json();rows=result.rows.filter(row=>row.kind==="trash");}catch{rows=null;}paint();}
  new MutationObserver(paint).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  load();
})();
