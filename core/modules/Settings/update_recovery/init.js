;(() => {
  "use strict";
  const locales=/*component-locales*/;
  const root=document.querySelector("[data-update-recovery]");
  if(!root)return;
  const card=root.closest(".card"),check=root.querySelector("[data-update-check]"),update=root.querySelector('[data-update-action="update"]'),recover=root.querySelector('[data-update-action="recover"]');
  const status=root.querySelector("[data-update-state]"),last=root.querySelector("[data-update-last]"),table=root.querySelector("table"),logs=root.querySelector("[data-log-list]"),logDetails=root.querySelector("[data-update-logs]");
  const t=k=>(locales[document.documentElement.lang]||locales.en)[k]||locales.en[k]||k;
  const lang=()=>document.documentElement.lang||"ru";
  const ru=()=>lang()==="ru";
  const tr=(a,b)=>ru()?a:b;
  const name=row=>row.name?.[lang()]||row.name?.en||row.id;
  const el=(tag,value="")=>Object.assign(document.createElement(tag),{textContent:value});
  const fmt=value=>value?new Date(value).toLocaleString(lang()):"—";
  let data=null,selected=new Set(),confirmed=new Set(),requesting=false,awaiting=false,polling=false,auto=true,timer,task,error="",planGeneration=0,planning=false,plannedRelease=null,activeAction=null;
  const rank=row=>row.id==="x4.module.home"?-1:row.id==="x4.module.settings"?1:0;
  function order(rows){
    const sort=(a,b)=>name(a).localeCompare(name(b),lang())||a.id.localeCompare(b.id);
    const components=rows.filter(r=>r.kind==="component").sort(sort),modules=rows.filter(r=>r.kind==="module").sort((a,b)=>rank(a)-rank(b)||sort(a,b)),extensions=rows.filter(r=>r.kind==="extension");
    return components.concat(...modules.map(m=>[m,...extensions.filter(r=>r.parent===m.id).sort(sort)]),extensions.filter(r=>!modules.some(m=>m.id===r.parent)).sort(sort));
  }
  const rows=()=>Array.isArray(data?.components)?data.components:[];
  const locked=()=>requesting||awaiting||planning||data?.busy!==false;
  const applyAllowed=()=>!locked()&&data?.can_apply===true;
  const eligible=row=>row.enabled&&["update","repair"].includes(row.state)&&data?.can_apply===true;
  async function get(path){const res=await fetch("/api/installer/"+path,{cache:"no-store"});if(!res.ok)throw Error("unavailable");return res.json();}
  async function post(action,body){const res=await fetch("/api/installer/action",{method:"POST",cache:"no-store",headers:{"Content-Type":"application/json","X-X4-Action":action},body:JSON.stringify(body)});const result=await res.json();if(!res.ok)throw Error(result.error||"failed");return result;}
  function showHistory(row,trigger){
    const dialog=el("dialog");dialog.className="maintenance-history version-dialog";
    dialog.append(el("h2",t("versionHistory")+" · "+name(row)),el("p",row.id));
    if(row.installed)dialog.append(el("p",t("installed")+": "+row.installed));
    if(row.available&&row.available!==row.installed)dialog.append(el("p",t("available")+": "+row.available));
    if(!row.history?.length)dialog.append(el("p",t("none")));
    for(const entry of row.history||[]){
      const section=el("section");section.append(el("h3",entry.version));
      if(entry.date)section.append(el("time",fmt(entry.date)));
      section.append(el("p",entry.notes?.[lang()]||entry.notes?.en||entry.notes?.ru||""));dialog.append(section);
    }
    const finish=el("button",tr("Закрыть","Close"));finish.type="button";finish.className="secondary-button";finish.onclick=()=>dialog.close();dialog.append(finish);
    dialog.addEventListener("close",()=>{dialog.remove();trigger.focus()},{once:true});document.body.append(dialog);dialog.showModal();
  }
  async function plan(next){
    selected=new Set(next);confirmed.clear();plannedRelease=null;error="";
    const generation=++planGeneration;planning=selected.size>0;paint();
    if(!planning)return;
    try{const result=await post("selection",{ids:[...selected]});if(generation===planGeneration){confirmed=new Set(result.ids);plannedRelease=result.release;}}
    catch(e){if(generation===planGeneration){selected.clear();confirmed.clear();error=e.message;}}
    finally{if(generation===planGeneration){planning=false;paint();}}
  }
  function explanation(row,td){
    const add=(value)=>td.append(el("span",value));
    if(row.state==="development"||row.state==="withdrawn")add(tr("В разработке","In development"));
    else if(row.state==="disabled")add(tr(row.own_disabled?"Отключено":"Модуль отключён",row.own_disabled?"Disabled":"Module disabled"));
    else if(row.state==="repair"){add(t("repairState"));if(row.available&&row.available!==row.installed)add(t("updateState")+" "+row.available);}
    else if(row.state==="update")add(t("updateState")+" "+row.available);
    else if(row.state==="missing")add(t("missing"));
    else if(row.state==="newer")add(t("newer"));
    else if(row.state==="unchecked")add(row.integrity?tr("Целостность подтверждена; обновления не проверены","Integrity verified; updates not checked"):tr("Не проверено","Not checked"));
    if(confirmed.has(row.id)&&!selected.has(row.id))add(tr("Необходимая зависимость","Required dependency"));
    if(row.enabled&&(row.state==="repair"||row.state==="missing")){
      const fix=el("button",row.state==="missing"?tr("Установить","Install"):tr("Восстановить","Repair"));fix.type="button";fix.className="secondary-button";fix.disabled=!applyAllowed();
      fix.onclick=async()=>{await plan([row.id]);if(confirmed.size)start("repair");};td.append(fix);
    }
  }
  function paint(){
    card.querySelector("h2").textContent=t("title");
    root.querySelectorAll("[data-label]").forEach(n=>n.textContent=t(n.dataset.label));
    check.textContent=data?.busy&&["check","verify"].includes(data?.operation?.operation)?tr("Проверка…","Checking…"):tr("Проверить","Check");
    check.disabled=locked()||!(data?.can_check||data?.can_verify);
    check.classList.toggle("maintenance-busy",!!(requesting||awaiting||data?.busy)&&["check","verify"].includes(activeAction||data?.operation?.operation));
    last.textContent=fmt(data?.last_check||data?.last_verification);
    update.textContent=t("update")+(confirmed.size?" ("+confirmed.size+")":"");update.disabled=!applyAllowed()||!confirmed.size;
    recover.textContent=t("recover");recover.hidden=!data?.pending_recovery;recover.disabled=locked()||!data?.can_recover;
    const op=data?.operation;const phase=op?.phase?t(op.phase==="verify"?"verifyPhase":op.phase)+(op.component?" · "+op.component:""):"";
    status.textContent=error?t(error):!data?t("loading"):locked()?phase||t("waiting"):data.pending_recovery?t("pending"):!data.helper_available?t("helper"):data.printer_state!=="idle"?t(data.printer_state==="unknown"?"unknown":"printing"):!data.server_online?t("offline"):data.helper_upgrade_required?t("helper_upgrade_requires_putty"):phase;
    const head=el("tr");
    for(const [key,text] of [["switch",tr("Вкл.","On")],["name",tr("Название","Name")],["id","ID"],["version",tr("Версия","Version")],["explanation",tr("Пояснение","Explanation")]]){
      const th=el("th",text);th.className="maintenance-"+key;th.scope="col";head.append(th);
    }
    const th=el("th"),label=el("label"),all=el("input");th.className="maintenance-selection";label.className="maintenance-select-all";all.type="checkbox";
    const choices=rows().filter(r=>eligible(r)&&r.state==="update").map(r=>r.id);
    all.checked=!!choices.length&&choices.every(id=>confirmed.has(id));all.indeterminate=!all.checked&&confirmed.size>0;all.disabled=!applyAllowed()||!choices.length;all.setAttribute("aria-label",tr("Выбрать всё","Select all"));
    all.onchange=()=>plan(all.checked?choices:[]);label.append(all,el("span",tr("Выбрать всё","Select all")));th.append(label);head.append(th);table.tHead.replaceChildren(head);
    const body=table.tBodies[0];body.replaceChildren();
    for(const row of order(rows())){
      const line=el("tr");line.dataset.componentId=row.id;line.dataset.kind=row.kind;line.dataset.parentId=row.parent||"";line.dataset.status=row.state;
      const sw=el("td");sw.className="maintenance-switch-cell";
      if(row.protected)sw.append(el("span","—"));
      else{const toggle=el("button");toggle.type="button";toggle.className="maintenance-toggle";toggle.setAttribute("role","switch");toggle.setAttribute("aria-checked",String(row.enabled&&!!row.installed));toggle.setAttribute("aria-label",name(row));toggle.disabled=locked()||!data?.can_toggle||!row.installed||row.state==="development"||row.state==="withdrawn"||(!row.enabled&&!row.own_disabled);
        toggle.onclick=async()=>{if(!window.confirm(tr("Изменить состояние "+name(row)+"?","Change state of "+name(row)+"?")))return;requesting=true;paint();try{await post("toggle",{id:row.id,enabled:!row.own_disabled,confirm:true});selected.clear();confirmed.clear();location.reload();}catch(e){error=e.message;}finally{requesting=false;paint();schedule(500);}};
        sw.append(toggle);}
      const nm=el("td",name(row));nm.className="maintenance-name";const id=el("td",row.id);id.className="maintenance-id";
      const v=el("td");v.className="maintenance-version";const link=el("button",row.installed||row.available||"—");link.type="button";link.className="maintenance-version-link";link.dataset.state=row.state==="repair"?"damaged":row.state;link.onclick=()=>showHistory(row,link);v.append(link);
      const note=el("td");note.className="maintenance-explanation";explanation(row,note);
      const cell=el("td");cell.className="maintenance-selection";const box=el("input");box.type="checkbox";box.checked=confirmed.has(row.id)||selected.has(row.id);box.disabled=!applyAllowed()||!eligible(row)||row.state!=="update"||confirmed.has(row.id)&&!selected.has(row.id);box.setAttribute("aria-label",name(row));
      box.onchange=()=>{const next=new Set(selected);if(box.checked)next.add(row.id);else next.delete(row.id);plan(next);};cell.append(box);line.append(sw,nm,id,v,note,cell);body.append(line);
    }
  }
  function schedule(ms){clearTimeout(timer);timer=setTimeout(poll,ms);}
  function finish(){task?.finish();task=null;}
  async function poll(){
    if(polling)return;polling=true;
    try{
      data=await get("status");awaiting=false;if(!data.busy)activeAction=null;
      if(data.busy===true&&["update","repair","recover"].includes(data.operation?.operation)){
        if(!task&&typeof x4StartProgress==="function")task=x4StartProgress();
        task?.step();
      }else if(!requesting)finish();
      if(auto){auto=false;if(data.server_online&&data.can_check)await start("check",true);}
      if(logDetails.open){const r=await get("logs");logs.replaceChildren(...(r.entries||[]).slice(-200).reverse().map(x=>el("p",fmt(x.at)+" · "+t(x.phase)+(x.component?" · "+x.component:""))));}
    }catch(e){error=e.message;finish();}finally{polling=false;paint();schedule(data?.busy||awaiting?1500:10000);}
  }
  async function start(action,automatic=false){
    if(requesting||awaiting||planning)return;
    const mutating=["update","repair","recover"].includes(action);
    if(mutating&&!window.confirm(t("confirm")+(action==="recover"?"":"\n"+[...confirmed].join("\n"))))return;
    if(!automatic&&mutating&&typeof x4StartProgress==="function")task=x4StartProgress();
    requesting=true;activeAction=action;error="";paint();
    try{const payload=mutating?action==="recover"?{confirm:true}:{confirm:true,ids:[...selected],confirmed:[...confirmed],release:plannedRelease}:{};const result=await post(action,payload);if(result.accepted!==true)throw Error("failed");awaiting=true;selected.clear();confirmed.clear();}
    catch(e){error=e.message;activeAction=null;finish();}finally{requesting=false;paint();schedule(700);}
  }
  check.onclick=()=>start(data?.server_online?"check":"verify");
  update.onclick=()=>start("update");recover.onclick=()=>start("recover");
  logDetails.addEventListener("toggle",()=>{if(logDetails.open)poll();});
  new MutationObserver(paint).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  paint();poll();
})();
