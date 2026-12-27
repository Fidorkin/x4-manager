;(() => {
  const title=document.querySelector(".printer-model-title");
  if(!title)return;
  const badge=document.createElement("span");
  badge.className="printer-state-badge";badge.setAttribute("role","status");
  title.after(badge);
  const words={printing:["Печатает","Printing"],idle:["Простой","Idle"],paused:["Пауза","Paused"],unknown:["Неизвестно","Unknown"]};
  let state="unknown",details=null,pending=false,checking=false;
  const label=(ru,en)=>document.documentElement.lang==="ru"?ru:en;
  function paint(){
    badge.dataset.state=state;badge.textContent=label(...words[state]);
    const text=(id,value)=>{const node=document.getElementById(id);if(node)node.textContent=value};
    const klipper=details?.klipper,fluidd=details?.fluidd;
    text("demo-klipper-port",klipper?.serial||"—");
    text("klipper-port-status",klipper?.state==="ready"?label("Klipper готов","Klipper ready"):klipper?.state==="configured"?label("Настроен, связь не подтверждена","Configured, connection unverified"):label("Не проверено","Not checked"));
    text("demo-fluidd-address",fluidd?.address||"—");
    text("fluidd-address-status",fluidd?.state==="ready"?label("Доступен","Available"):label("Не проверено","Not checked"));
  }
  async function get(path){
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),9000);
    try{const response=await fetch(path,{cache:"no-store",signal:controller.signal});if(!response.ok)throw Error("status");return await response.json()}
    finally{clearTimeout(timer)}
  }
  async function poll(){
    if(pending)return;pending=true;
    try{const value=await get("/api/print-state");state=Object.prototype.hasOwnProperty.call(words,value.state)?value.state:"unknown"}
    catch{state="unknown"}
    finally{pending=false;paint()}
  }
  async function observe(){
    if(checking)return;checking=true;
    try{details=await get("/api/printer-observation")}
    catch{details=null}
    finally{checking=false;paint()}
  }
  new MutationObserver(paint).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden){poll();observe()}});
  paint();poll();observe();
  setInterval(()=>{if(!document.hidden)poll()},3000);
  setInterval(()=>{if(!document.hidden)observe()},30000);
})();
