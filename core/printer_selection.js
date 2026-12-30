;(() => {
  const home = document.querySelector('.page[data-view="home"]');
  const top = document.querySelector('.topbar');
  const actions = top?.querySelector('.topbar-actions');
  if (!home || !top || !actions) return;
  const ru = () => document.documentElement.lang === "ru";
  const label = (a,b) => ru() ? a : b;
  const node = (tag, cls, text="") => {
    const el = document.createElement(tag); if (cls) el.className=cls; el.textContent=text; return el;
  };
  const title = node("button","printer-model-title");
  title.type="button"; title.setAttribute("aria-controls","printer-model-picker");
  top.insertBefore(title,actions);
  top.classList.add("has-printer-model");
  const picker = node("article","card printer-model-picker"); picker.id="printer-model-picker"; picker.hidden=true;
  const header=node("div","card-header"), heading=node("h2"); header.append(heading,node("span","card-version","v0.1.0"));
  const body=node("div","card-body");
  const status=node("p","printer-model-status"); status.setAttribute("role","status");
  const form=node("div","printer-model-form");
  const makerLabel=node("label"), modelLabel=node("label");
  const makerText=node("span"), modelText=node("span");
  const maker=node("select"), model=node("select");
  maker.id="printer-manufacturer";model.id="printer-model";maker.required=model.required=true;
  makerLabel.append(makerText,maker);modelLabel.append(modelText,model);
  const confirm=node("button","secondary-button");confirm.type="button";
  form.append(makerLabel,modelLabel,confirm);
  body.append(status,form);picker.append(header,body);home.prepend(picker);
  let state=null, pending=false, sequence=0, failed=false, opened=false;
  const selectedModel = (entry) => {
    if(entry?.model==="other")return "Unknown";
    const profile=state?.profiles?.find(p=>p.manufacturer.id===entry?.manufacturer);
    const m=profile?.models?.find(m=>m.id===entry?.model);
    return m ? profile.manufacturer.name+" "+(m.id==="x4-pro"?"X4 Pro":m.id==="x4-plus"?"X4 Plus":m.name) : "";
  };
  function options(select, rows, value) {
    select.replaceChildren(...rows.map(row=>{
      const option=node("option","",row.id==="other"?(select===maker?label("Другой","Other"):label("Другая","Other")):select===model&&row.id==="x4-pro"?"X4 PRO":select===model&&row.id==="x4-plus"?"X4 PLUS":row.name);option.value=row.id;return option;
    }));
    if(rows.some(row=>row.id===value))select.value=value;
  }
  function fillModels(preferred) {
    const profile=state?.profiles?.find(p=>p.manufacturer.id===maker.value);
    const rows=profile?.models||[];
    options(model,[{id:"",name:label("Выберите модель","Choose model")},...rows],preferred||(maker.value==="other"?"other":""));
  }
  function fill(preferred) {
    const entries=state?.profiles||[];
    options(maker,entries.map(p=>p.manufacturer),preferred?.manufacturer);
    fillModels(preferred?.model);
  }
  function paint() {
    heading.textContent=label("Выбор принтера","Select printer");
    makerText.textContent=label("Производитель","Manufacturer");
    modelText.textContent=label("Модель","Model");
    confirm.textContent=label("Подтвердить","Confirm");
    if(model.options[0]?.value==="")model.options[0].textContent=label("Выберите модель","Choose model");
    for(const option of maker.options) if(option.value==="other")option.textContent=label("Другой","Other");
    for(const option of model.options) if(option.value==="other")option.textContent=label("Другая","Other");
    const selected=selectedModel(state?.selected), detected=selectedModel(state?.detected);
    title.textContent=selected||label("Выбрать принтер","Select printer");
    const printerHeading=document.getElementById("board-name");
    if(printerHeading){printerHeading.removeAttribute("data-i18n");printerHeading.textContent=selected||label("Принтер","Printer");}
    title.classList.toggle("printer-model-required",!selected);
    heading.classList.toggle("printer-model-required",!selected);
    const other=state?.selected?.model==="other";
    title.classList.toggle("printer-model-match",Boolean(selected&&!failed&&state?.status==="match"));
    title.classList.toggle("printer-model-warning",Boolean(selected&&!other&&(failed||state?.status!=="match")));
    title.classList.toggle("printer-model-other",Boolean(other));
    title.setAttribute("aria-expanded",String(!picker.hidden));
    title.title=other?label("Модель не входит в список поддерживаемых","Model is not in the supported list"):failed?label("Не удалось проверить модель","Could not check model"):state?.status==="mismatch"?label("Системные данные не совпадают с выбором","System data does not match your selection"):state?.status==="unknown"?label("Недостаточно данных для проверки","Not enough data to verify"):label("Выбрать модель принтера","Choose printer model");
    status.textContent=pending&&!state?label("Проверка данных…","Checking data…"):failed?label("Не удалось получить данные Manager. Повторите проверку.","Could not read Manager data. Try again."):
      detected?label("Совпадение по плате и Z: ","Board and Z match: ")+detected+" (Z "+state.z_max+" mm)":
      label("Недостаточно данных о плате, Klipper или Z. Выберите модель вручную.","Insufficient board, Klipper or Z evidence. Choose a model manually.");
    maker.disabled=model.disabled=pending||!state||failed;
    confirm.disabled=maker.disabled||!model.value;
    const diagnostic=document.getElementById("report-model");
    const value=!failed&&state?.status==="match"?state.selected.model:"";
    if(diagnostic&&diagnostic.value!==value){diagnostic.value=value;document.getElementById("run-report")?.click();}
  }
  function open() {
    opened=true;picker.hidden=false;
    if(location.hash!=="#home")location.hash="#home";
    fill(state?.selected||state?.detected);
    paint();
  }
  title.onclick=()=>{open();if(failed)check();};
  maker.onchange=()=>{fillModels();paint();};
  model.onchange=paint;
  async function check(save,foreground=true) {
    if(pending)return;
    const task=foreground&&typeof x4StartProgress==="function"?x4StartProgress():null;
    const ticket=++sequence;pending=true;paint();
    try{
      const response=await fetch("/api/printer-model",save?{method:"POST",headers:{"Content-Type":"application/json","X-X4-Action":"confirm-printer"},body:JSON.stringify(save)}:{cache:"no-store"});
      if(!response.ok)throw Error("status");
      const next=await response.json();if(ticket!==sequence)return;
      if(!Array.isArray(next.profiles)||!["unselected","match","mismatch","unknown","other"].includes(next.status))throw Error("invalid");
      state=next;failed=false;
      if(save){opened=false;picker.hidden=true;}
      else if(!state.selected){open();}
      else if(opened)fill({manufacturer:maker.value,model:model.value});
    }catch(error){failed=true;if(!state?.selected&&!opened)open();}
    finally{task?.finish();if(ticket===sequence){pending=false;paint();}}
  }
  confirm.onclick=()=>{
    if(pending||!maker.value||!model.value)return;
    check({manufacturer:maker.value,model:model.value,confirm:true});
  };
  new MutationObserver(paint).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)check(null,false);});
  window.addEventListener("pageshow",event=>{if(event.persisted)check(null,false);});
  check();
})();
