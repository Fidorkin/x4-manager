;(() => {
  const locales = /*component-locales*/;
  const body=document.querySelector("[data-update-recovery]");
  if(!body)return;
  const card=body.closest(".card"),check=card.querySelector("[data-update-check]");
  const tabs=[...body.querySelectorAll("[data-update-tab]")];
  const panels=[...body.querySelectorAll("[data-update-tab-panel]")];
  let tab="update";
  try{const saved=sessionStorage.getItem("x4-update-tab");if(tabs.some(b=>b.dataset.updateTab===saved))tab=saved;}catch{}
  const tabLabels={update:["Обновление","Update"],modules:["Модули","Modules"],trash:["Корзина","Trash"],backups:["Резервные копии","Backups"],settings:["Настройки","Settings"]};
  function showTab(next){
    tab=next;
    for(const button of tabs){
      const on=button.dataset.updateTab===tab;
      button.setAttribute("aria-selected",String(on));
      button.tabIndex=on?0:-1;
      button.textContent=tabLabels[button.dataset.updateTab][document.documentElement.lang==="ru"?0:1];
    }
    for(const panel of panels){
      panel.hidden=panel.dataset.updateTabPanel!==tab;
      for(const detail of panel.querySelectorAll(":scope > details.x4-components"))detail.open=!panel.hidden;
    }
    try{sessionStorage.setItem("x4-update-tab",tab)}catch{}
  }
  for(const [index,button] of tabs.entries()){
    button.id="update-tab-"+button.dataset.updateTab;
    const panel=panels.find(p=>p.dataset.updateTabPanel===button.dataset.updateTab);
    panel.id="update-panel-"+button.dataset.updateTab;panel.setAttribute("aria-labelledby",button.id);
    button.setAttribute("aria-controls",panel.id);
    button.onclick=()=>showTab(button.dataset.updateTab);
    button.onkeydown=event=>{
      if(!["ArrowLeft","ArrowRight","Home","End"].includes(event.key))return;
      event.preventDefault();
      const next=event.key==="Home"?0:event.key==="End"?tabs.length-1:(index+(event.key==="ArrowLeft"?-1:1)+tabs.length)%tabs.length;
      tabs[next].click();tabs[next].focus();
    };
  }
  showTab(tab);
  new MutationObserver(()=>showTab(tab)).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  const t=k=>(locales[document.documentElement.lang]||locales.en)[k]||locales.en[k]||k;
  const actions=Object.fromEntries([...body.querySelectorAll("[data-update-action]")].map(b=>[b.dataset.updateAction,b]));
  const status=body.querySelector("[data-update-state]"),components=body.querySelector("[data-component-list]");
  const logs=body.querySelector("[data-log-list]"),logDetails=body.querySelector("[data-update-logs]");
  let data=null,entries=[],autoPending=true,requesting=false,polling=false,task=null,awaiting=false,lastStep="",failureSince=0,error=null,timer;
  const fmt=value=>value?new Date(value).toLocaleString(document.documentElement.lang):"—";
  const phase=k=>t(k==="verify"?"verifyPhase":k||"none");
  const componentState=k=>t(k==="repair"?"repairState":k==="update"?"updateState":k);
  function node(tag,value){const el=document.createElement(tag);el.textContent=value;return el}
  function activeTask(){if(!task&&typeof x4StartProgress==="function")task=x4StartProgress()}
  function finish(){task?.finish();task=null;lastStep=""}
  function paint(){
    card.querySelector("h2").textContent=t("title");check.textContent=t("check");
    for(const el of body.querySelectorAll("[data-label]"))el.textContent=t(el.dataset.label);
    for(const [key,button] of Object.entries(actions))button.textContent=t(key);
    const rows=Array.isArray(data?.components)?data.components:[];
    const val={lastCheck:fmt(data?.last_check),installed:data?.installed_release||"—",available:data?.release||"—",lastVerify:fmt(data?.last_verification)};
    for(const el of body.querySelectorAll("[data-value]"))el.textContent=val[el.dataset.value];
    const locked=requesting||awaiting||data?.busy!==false||!!failureSince;
    check.disabled=locked||!data?.can_check;
    actions.verify.disabled=locked||!data?.can_verify;
    actions.update.hidden=!rows.some(x=>x.state==="update"||x.state==="withdrawn");
    actions.repair.hidden=!rows.some(x=>x.state==="repair"||x.state==="missing");
    actions.recover.hidden=!data?.pending_recovery;
    actions.update.disabled=actions.repair.disabled=locked||!data?.can_apply;
    actions.recover.disabled=locked||!data?.can_recover;
    const op=data?.operation;
    const stateText=op?.phase?phase(op.phase)+(op.component?" · "+op.component:""):"";
    status.textContent=error?t(error):failureSince?t(awaiting||data?.busy?"waiting":"unavailable"):
      !data?t("loading"):locked&&stateText?stateText:data.pending_recovery?t("pending"):
      !data.helper_available?t("helper"):data.helper_upgrade_required?t("helper_upgrade_requires_putty"):!data.server_online?t("offline"):
      data.printer_state!=="idle"?t(data.printer_state==="unknown"?"unknown":"printing"):
      stateText||(rows.length&&rows.every(x=>x.state==="current")?t("noChanges"):"");
    components.replaceChildren();
    if(!rows.length)components.append(node("p",t("none")));
    for(const row of rows){
      const line=node("div","");line.className="update-component";line.dataset.state=row.state;
      const installed=row.installed||(row.state==="current"?row.available:"—");
      line.append(node("span",row.id.replace(/^x4\./,"")),node("span",installed+" → "+(row.available||"—")),node("span",componentState(row.state)));
      components.append(line);
    }
    logs.replaceChildren();
    if(!entries.length)logs.append(node("p",t("none")));
    for(const row of entries.slice().reverse()){
      const line=node("div","");line.className="update-log";
      line.append(node("time",fmt(row.at)),node("span",phase(row.phase)+(row.component?" · "+row.component:"")+(row.error?" · "+t(row.error):"")));
      logs.append(line);
    }
  }
  async function get(path){
    const res=await fetch("/api/installer/"+path,{cache:"no-store"});
    if(!res.ok)throw Error("unavailable");return res.json();
  }
  async function loadLogs(){try{const result=await get("logs");entries=Array.isArray(result.entries)?result.entries:[];paint()}catch(_){/* keep last known log */}}
  function schedule(ms){clearTimeout(timer);timer=setTimeout(poll,ms)}
  async function poll(){
    if(polling)return;
    polling=true;
    try{
      const current=await get("status");
      data=current;failureSince=0;
      // The service may have completed before the browser reconnects.
      awaiting=false;
      if(data.busy===true){
        if(["update","repair","recover"].includes(data.operation?.operation))activeTask();
        const step=(data.operation?.phase||"")+"/"+(data.operation?.component||"");
        if(step!==lastStep){task?.step();lastStep=step}
      }else if(!requesting)finish();
      if(autoPending){
        autoPending=false;
        if(data.server_online===true&&data.can_check===true)await start("check",true);
      }
      if(logDetails.open)loadLogs();
    }catch(_){
      if(!failureSince)failureSince=Date.now();
      if(Date.now()-failureSince>90000){awaiting=false;finish()}
    }finally{
      polling=false;paint();
      schedule(data?.busy||awaiting||requesting||failureSince?2000:10000);
    }
  }
  async function start(action,automatic=false){
    if(requesting||awaiting)return;
    const mutating=["update","repair","recover"].includes(action);
    if(mutating&&!window.confirm(t("confirm")))return;
    if(!automatic)activeTask();
    requesting=true;error=null;paint();
    try{
      const res=await fetch("/api/installer/action",{method:"POST",cache:"no-store",
        headers:{"Content-Type":"application/json","X-X4-Action":action},
        body:JSON.stringify(mutating?{confirm:true}:{})});
      const result=await res.json();
      if(!res.ok||result.accepted!==true)throw Error(result.error||"failed");
      awaiting=true;
    }catch(e){error=e.message in locales.en?e.message:"failed";finish()}
    finally{requesting=false;paint();schedule(700)}
  }
  check.onclick=()=>start("check");
  for(const [key,button] of Object.entries(actions))button.onclick=()=>start(key);
  logDetails.addEventListener("toggle",()=>{if(logDetails.open)loadLogs()});
  new MutationObserver(paint).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden){clearTimeout(timer);poll()}});
  paint();poll();
})();
