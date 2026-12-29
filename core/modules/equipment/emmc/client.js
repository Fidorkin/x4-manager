  function formatStorageBytes(value) {
    if (typeof value !== "number" || !isFinite(value) || value < 0) return "—";
    return (value/1073741824).toLocaleString(activeLanguage === "ru" ? "ru-RU" : "en-US",
      {minimumFractionDigits:1,maximumFractionDigits:1})+" GiB";
  }
  function formatUnallocatedBytes(value) {
    if (!Number.isSafeInteger(value) || value<0)return "—";
    if(value>=1073741824)return formatStorageBytes(value);
    return (value/1048576).toLocaleString(activeLanguage==="ru"?"ru-RU":"en-US",{maximumFractionDigits:1})+" MiB";
  }
  function updateRootStorage(storage) {
    lastRootFilesystem = storage;
    const meter=document.getElementById("root-storage-meter");
    if(!meter)return;
    const ru=activeLanguage==="ru",valid=storage?.mountpoint==="/"&&
      [storage.total_bytes,storage.used_bytes,storage.available_bytes].every(Number.isSafeInteger)&&
      storage.total_bytes>0&&storage.used_bytes>=0&&storage.available_bytes>=0&&
      storage.used_bytes+storage.available_bytes<=storage.total_bytes;
    const confirmed=valid&&storage.backing_device_confirmed===true&&
      Number.isSafeInteger(storage.unallocated_bytes)&&storage.unallocated_bytes>=0;
    const tail=confirmed?storage.unallocated_bytes:0;
    const total=valid?storage.total_bytes+tail:0;
    const used=valid?storage.used_bytes:0,free=valid?storage.available_bytes:0;
    const reserved=valid?storage.total_bytes-used-free:0;
    const percent=valid?Math.round(used/storage.total_bytes*100):0;
    const unallocated=formatUnallocatedBytes(confirmed?tail:null);
    const segments={used,free,reserved,unallocated:tail};
    const titles=ru?{used:"Занято",free:"Доступно пользователю",reserved:"Зарезервировано файловой системой",unallocated:"Не размечено"}:
      {used:"Used",free:"Available",reserved:"Filesystem reserved",unallocated:"Unallocated"};
    Object.entries(segments).forEach(([key,bytes])=>{
      const el=document.getElementById("emmc-segment-"+key);
      if(!el)return;
      el.style.width=total?String(bytes/total*100)+"%":"0%";
      el.title=titles[key]+": "+(key==="unallocated"?unallocated:formatStorageBytes(bytes));
    });
    meter.hidden=!valid;
    meter.setAttribute("aria-valuenow",String(percent));
    meter.setAttribute("aria-valuetext",titles.used+": "+percent+"%, "+titles.free+": "+formatStorageBytes(valid?free:null)+", "+titles.unallocated+": "+unallocated);
    displayValue("emmc-unallocated-label",titles.unallocated);
    displayValue("root-storage-unallocated",unallocated);
    const legend=document.getElementById("root-storage-unallocated");
    if(legend)legend.title=confirmed?(ru?"Проверенная область после последнего раздела":"Verified space after the last partition"):(ru?"Таблица разделов не подтверждена":"Partition table not verified");
    displayValue("root-storage-percent",valid?"( "+percent+" % )":"");
    displayValue("root-storage-used",valid?formatStorageBytes(used):"—");
    displayValue("root-storage-total",valid?formatStorageBytes(total):"—");
    const totalLabel=document.getElementById("root-storage-total");
    if(totalLabel)totalLabel.title=confirmed?(ru?"Файловая система и неразмеченная область; без других разделов и служебных секторов":"Filesystem and unallocated space; excludes other partitions and metadata"):(ru?"Объём файловой системы":"Filesystem capacity");
    displayValue("root-storage-available",valid?formatStorageBytes(free):"—");
  }
  (() => {
    const panel=document.getElementById("emmc-panel");
    if(!panel)return;
    const card=panel.closest(".card");
    const tabs=[...card.querySelectorAll("[data-emmc-tab]")];
    const label=(ru,en)=>activeLanguage==="ru"?ru:en;
    const labels={expand:["Разметка","Partition layout"],clean:["Очистка","Cleanup"],diagnose:["Диагностика","Diagnostics"]};
    const el=(tag,text="",className="")=>{const e=document.createElement(tag);e.textContent=text;e.className=className;return e;};
    const tabKey="x4-manager-emmc-tab",checkKey=tab=>"x4-manager-emmc-last-"+tab;
    let expansionMode="recommended";
    let active=getPreference(tabKey),busy=false,stage="",checked=null,selected=new Set(),opened=false,categoryEnabled=false,results=[];
    if(!Object.hasOwn(labels,active))active=null;
    const validDate=value=>typeof value==="string"&&Number.isFinite(Date.parse(value))?value:null;
    const timestamp=tab=>validDate(getPreference(checkKey(tab)));
    function saveCheck(result){const value=validDate(result?.checked_at);if(value&&active)setPreference(checkKey(active),value);}
    function warning(text){if(typeof x4ShowWarning==="function")x4ShowWarning(text);}
    function confirmAction(text){
      return new Promise(resolve=>{
        const dialog=el("dialog","","version-dialog"),body=el("div","","version-dialog-body");
        body.append(el("p",text));
        const actions=el("div","","emmc-actions");
        const close=btn(label("Отмена","Cancel"),()=>dialog.close("cancel"));
        const confirm=btn(label("Подтвердить","Confirm"),()=>dialog.close("confirm"));
        actions.append(close,confirm);body.append(actions);dialog.append(body);
        const focus=document.activeElement;
        dialog.addEventListener("close",()=>{const accepted=dialog.returnValue==="confirm";dialog.remove();focus?.focus?.();resolve(accepted);},{once:true});
        document.body.append(dialog);dialog.showModal();close.focus();
      });
    }
    const request=async(action,body={})=>{
      const response=await fetch("/api/components",{method:"POST",headers:{"X-X4-Action":action,"Content-Type":"application/json"},body:JSON.stringify(body)});
      const value=await response.json();
      if(!response.ok)throw Error(value.error||"request_failed");
      return value;
    };
    const btn=(name,fn)=>{const b=el("button",name,"secondary-button");b.type="button";b.onclick=fn;return b;};
    const size=bytes=>bytes>=1e9?new Intl.NumberFormat(activeLanguage==="ru"?"ru-RU":"en-US",{maximumFractionDigits:2}).format(bytes/1e9)+" GB":new Intl.NumberFormat(activeLanguage==="ru"?"ru-RU":"en-US",{maximumFractionDigits:1}).format(bytes/1e6)+" MB";
    const statusText=status=>({
      unconfigured:label("Каталог очистки ещё не настроен.","Cleanup catalog not configured."),
      printer_or_os_unknown:label("Подтвердите модель принтера и поддерживаемый Debian.","Confirm the printer model and supported Debian."),
      unavailable:label("Нет проверенного каталога очистки.","No verified cleanup catalog."),
      maintenance_unavailable:label("Защищённое разрешение на очистку не настроено.","Protected cleanup permission is not configured."),
      invalid_catalog:label("Подпись каталога не подтверждена.","Catalog signature not verified."),
      policy_not_confirmed:label("Ревизия каталога не подтверждена защищённым помощником.","Catalog revision not confirmed by the protected helper."),
      stale:label("Сервер недоступен. Удаление заблокировано до проверки каталога.","Server unavailable. Deletion blocked until catalog is verified."),
      offline:label("Используется сохранённый проверенный каталог.","Using the saved verified catalog."),
      bundled:label("Используется встроенный проверенный каталог.","Using the built-in verified catalog.")
    }[status]||"");
    async function check(){
      if(busy)return;busy=true;stage="check";checked=null;selected.clear();opened=false;categoryEnabled=false;results=[];render();
      const task=typeof x4StartProgress==="function"?x4StartProgress():null;
      try{
        if(active==="clean")checked=await request("emmc-check");
        else checked=await request(active==="expand"?"emmc-expansion-check":"emmc-diagnose",active==="expand"?{mode:expansionMode}:{});
        saveCheck(checked);
      }catch{warning(label("Проверка не выполнена.","Check failed."));}
      finally{task?.finish();busy=false;render();}
    }
    /*tab:partition*/
    /*tab:cleanup*/
    /*tab:diagnostics*/
    function render(){
      tabs.forEach(b=>{b.textContent=label(...labels[b.dataset.emmcTab]);b.setAttribute("aria-selected",String(b.dataset.emmcTab===active));b.disabled=busy;});
      panel.replaceChildren();panel.hidden=!active;
      if(!active)return;
      const actions=el("div","","emmc-actions emmc-check-row");
      const date=timestamp(active);
      actions.append(el("span",label("Последняя проверка","Last check")+": "+(date?new Date(date).toLocaleString(activeLanguage==="ru"?"ru-RU":"en-US"):"—"),"emmc-last-check"));
      const checkButton=btn(busy?label("Выполняется…","Working…"):label("Проверить","Check"),check);checkButton.disabled=busy;actions.append(checkButton);
      panel.append(actions,el("hr","","emmc-divider"));
      if(active==="expand"){
        const modes=el("div","","emmc-actions");
        for(const [value,title] of [["recommended",label("Рекомендуемый","Recommended")],["maximum",label("Максимальный","Maximum")]]){
          const option=el("label"),radio=el("input");
          radio.type="radio";radio.name="emmc-expansion-mode";radio.checked=expansionMode===value;radio.disabled=busy;
          radio.onchange=()=>{expansionMode=value;checked=null;render();};
          option.append(radio,document.createTextNode(title));modes.append(option);
        }
        panel.append(modes);
      }
      const operationActions=el("div","","emmc-actions");
      if(busy){
        checkButton.className="secondary-button x4-operation-button busy";
        checkButton.setAttribute("aria-busy","true");
        const stages={check:label("Проверка накопителя…","Checking storage…"),expand:label("Расширение накопителя и проверка результата…","Expanding storage and verifying result…"),remove:label("Удаление выбранных файлов…","Removing selected files…"),verify:label("Проверка результата…","Verifying result…")};
        const phase=el("span",stages[stage]||stages.check,"x4-operation-stage");phase.setAttribute("role","status");operationActions.append(phase);
      }
      if(active==="expand"){
        const expandButton=btn(label("Расширить","Expand"),expand);
        expandButton.disabled=busy||!checked?.can_expand;operationActions.append(expandButton);
      }
      if(active==="clean"&&checked?.can_delete&&checked.files.length){
        const removeButton=btn(label("Удалить безвозвратно","Delete permanently"),remove);
        removeButton.classList.add("emmc-delete");removeButton.disabled=busy||!selected.size;operationActions.append(removeButton);
      }
      if(operationActions.childNodes.length)panel.append(operationActions);
      if(checked){
                if(active==="clean")renderCleanup();
        else if(active==="expand")renderPartition();
        else renderDiagnostics();
      }
      for(const row of results){
        const ok=row.status==="deleted";
        panel.append(el("p",row.path+" · "+(ok?label("Удалён","Deleted"):label("Не удалён","Not deleted")),"emmc-result "+(ok?"emmc-ok":"emmc-error")));
      }
    }
    tabs.forEach(b=>b.onclick=()=>{if(busy)return;active=active===b.dataset.emmcTab?null:b.dataset.emmcTab;setPreference(tabKey,active||"");checked=null;results=[];selected.clear();opened=false;categoryEnabled=false;render();});
    new MutationObserver(render).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
    render();
    // One background synchronization on entering Manager, respecting its local mode.
    request("emmc-catalog-sync").catch(()=>{});
  })();
