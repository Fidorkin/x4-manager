;(() => {
  const top=document.querySelector(".topbar"),actions=top?.querySelector(".topbar-actions");
  if(!top||!actions)return;
  const tr=key=>(X4PrinterSelectionLabels[document.documentElement.lang]||X4PrinterSelectionLabels.en)[key]||key;
  const node=(tag,cls="",text="")=>{const el=document.createElement(tag);if(cls)el.className=cls;el.textContent=text;return el;};
  const title=node("button","printer-model-title");
  title.type="button";title.setAttribute("aria-controls","printer-model-picker");title.setAttribute("aria-haspopup","dialog");
  top.insertBefore(title,actions);top.classList.add("has-printer-model");
  const {dialog,heading,close,status,sample,makerText,modelText,maker,model,checksHeading,checks,overall,retry,confirm}=x4PrinterSelectionModal(node);
  let state=null,pending=false,failed=false,offerPending=false;
  const selectedModel=entry=>{
    if(entry?.model==="other")return "Unknown";
    const profile=state?.profiles?.find(p=>p.manufacturer.id===entry?.manufacturer);
    const m=profile?.models?.find(m=>m.id===entry?.model);
    return m?profile.manufacturer.name+" "+(m.id==="x4-pro"?"X4 Pro":m.id==="x4-plus"?"X4 Plus":m.name):"";
  };
  function options(select,rows,value){
    select.replaceChildren(...rows.map(row=>{
      const option=node("option","",row.id==="other"?tr("other"):select===model&&row.id==="x4-pro"?"X4 PRO":select===model&&row.id==="x4-plus"?"X4 PLUS":row.name);
      option.value=row.id;return option;
    }));
    if(rows.some(row=>row.id===value))select.value=value;
  }
  function fillModels(preferred){
    const profile=state?.profiles?.find(p=>p.manufacturer.id===maker.value);
    options(model,[{id:"",name:tr("choose_model")},...(profile?.models||[])],preferred||(maker.value==="other"?"other":""));
  }
  function fill(preferred){
    options(maker,(state?.profiles||[]).map(p=>p.manufacturer),preferred?.manufacturer);
    fillModels(preferred?.model);
  }
  const statusKey=value=>["match","mismatch","unknown"].includes(value)?value:"unknown";
  function paintChecks(){
    const report=!pending&&!failed&&maker.value==="artillery"?state?.checks?.[model.value]:null;
    const rows=Array.isArray(report?.rows)?report.rows:[];
    const visible=rows;
    const unit=id=>["x_max","y_max","z_max"].includes(id)?" mm":id==="ram"?" MiB":"";
    checks.replaceChildren(...visible.map(row=>{
      const line=node("div","printer-model-check");line.setAttribute("role","listitem");
      const info=node("div","printer-model-check-info");
      info.append(node("strong","",tr(row.id)+(row.mode?" · "+tr(row.mode):"")),node("span","printer-model-actual",row.actual==null?tr("no_data"):String(row.actual)+unit(row.id)));
      if(row.expected!=null)info.append(node("span","printer-model-expected",tr("expected")+": "+row.expected+unit(row.id)));
      const result=node("span","printer-model-check-status",tr(statusKey(row.status)));result.dataset.status=statusKey(row.status);
      line.append(info,result);return line;
    }));
    if(!visible.length)checks.append(node("div","printer-model-check",tr(report?"no_criteria":"no_data")));
    const result=statusKey(report?.status);
    overall.dataset.status=result;overall.textContent=tr("overall")+": "+tr(result);
  }
  function paint(){
    heading.textContent=tr("heading");close.setAttribute("aria-label",tr("close"));
    makerText.textContent=tr("manufacturer");modelText.textContent=tr("model");
    retry.textContent=tr("recheck");confirm.textContent=tr("confirm");
    checksHeading.textContent=tr("checks");
    if(model.options[0]?.value==="")model.options[0].textContent=tr("choose_model");
    for(const select of [maker,model])for(const option of select.options)if(option.value==="other")option.textContent=tr("other");
    const selected=selectedModel(state?.selected),detected=selectedModel(state?.detected);
    title.textContent=selected||tr("choose_printer");
    const other=state?.selected?.model==="other";
    title.classList.toggle("printer-model-required",!selected);
    title.classList.toggle("printer-model-match",Boolean(selected&&!failed&&state?.status==="match"));
    title.classList.toggle("printer-model-warning",Boolean(selected&&!other&&(failed||state?.status!=="match")));
    title.classList.toggle("printer-model-other",Boolean(other));
    title.setAttribute("aria-expanded",String(dialog.open));
    title.title=other?tr("unsupported"):failed?tr("error"):state?.status==="mismatch"?tr("saved_mismatch"):state?.status==="unknown"?tr("unknown"):tr("heading");
    sample.hidden=!state?.sample;sample.textContent=tr("sample");
    status.textContent=pending?tr("checking"):failed?tr("error"):detected?tr("detected")+": "+detected:tr("manual");
    if(!pending&&!failed&&state?.table_status==="unavailable")status.textContent=tr("table_unavailable");
    if(!pending&&!failed&&selected)status.textContent+=" · "+tr("saved")+": "+selected;
    maker.disabled=model.disabled=pending||!state||failed;
    retry.disabled=pending;confirm.disabled=maker.disabled||!model.value;
    paintChecks();
    if(typeof x4PaintSelectedMacros==="function")x4PaintSelectedMacros(state,failed,selected,tr,()=>title.click());
    const diagnostic=document.getElementById("report-model");
    const value=!failed&&state?.status==="match"?state.selected.model:"";
    if(diagnostic&&diagnostic.value!==value){diagnostic.value=value;document.getElementById("run-report")?.click();}
  }
  function open(preferred){
    fill(preferred);
    if(!dialog.open)dialog.showModal();
    paint();
  }
  dialog.addEventListener("close",()=>paint());
  title.onclick=()=>{open(state?.selected||state?.detected);if(failed)check(null);};
  maker.onchange=()=>{fillModels();paint();};model.onchange=paint;
  async function check(save,foreground=true,offer=false){
    offerPending=offerPending||offer;
    if(pending)return;
    const task=foreground&&typeof x4StartProgress==="function"?x4StartProgress():null;
    pending=true;paint();
    try{
      const response=await fetch("/api/printer-model",save?{method:"POST",headers:{"Content-Type":"application/json","X-X4-Action":"confirm-printer"},body:JSON.stringify(save)}:{cache:"no-store"});
      if(!response.ok)throw Error("status");
      const next=await response.json();
      if(!Array.isArray(next.profiles)||!["unselected","match","mismatch","unknown","other"].includes(next.status))throw Error("invalid");
      state=next;failed=false;
      if(save){if(dialog.open)dialog.close();}
      else if(offerPending&&state.status!=="match"){open(state.selected||state.detected);}
      else if(dialog.open)fill(maker.value?{manufacturer:maker.value,model:model.value}:state.selected||state.detected);
    }catch{failed=true;if(offerPending&&!dialog.open)open(state?.selected);}
    finally{offerPending=false;task?.finish();pending=false;paint();}
  }
  retry.onclick=()=>check(null);
  confirm.onclick=()=>{
    if(pending||!maker.value||!model.value)return;
    check({manufacturer:maker.value,model:model.value,confirm:true});
  };
  new MutationObserver(paint).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)check(null,false);});
  window.addEventListener("pageshow",event=>{if(event.persisted)check(null,false,true);});
  check(null,true,true);
})();
