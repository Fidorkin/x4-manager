;(() => {
  const panel=document.querySelector("[data-settings-work-mode]");
  if(!panel)return;
  const tr=(ru,en)=>document.documentElement.lang==="ru"?ru:en;
  let mode=null,busy=false,error="";
  const modes=[["standard","Обычный","Standard"],["tester","Тестировщик","Tester"],["developer","Разработчик","Developer"]];
  async function call(action,body={}){const res=await fetch("/api/components",{method:"POST",headers:{"X-X4-Action":action,"Content-Type":"application/json"},body:JSON.stringify(body)});if(!res.ok)throw Error();return res.json();}
  function paint(){
    panel.replaceChildren();
    for(const [id,ru,en] of modes){const button=document.createElement("button");button.type="button";button.className="secondary-button";button.textContent=tr(ru,en);button.setAttribute("aria-pressed",String(mode===id));button.disabled=busy||!mode;
      button.onclick=async()=>{if(mode===id)return;busy=true;paint();try{const r=await call("release-mode",{mode:id,confirm:true});mode=r.mode;error="";}catch{error=tr("Действие не выполнено.","Operation failed.");}finally{busy=false;paint();}};panel.append(button);}
    if(error){const p=document.createElement("p");p.textContent=error;panel.append(p);}
  }
  async function load(){try{mode=(await call("release-mode-status")).mode;}catch{error=tr("Режим недоступен.","Mode unavailable.");}paint();}
  new MutationObserver(paint).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  load();
})();
