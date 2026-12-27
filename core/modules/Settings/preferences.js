;(() => {
  const panel=document.querySelector('[data-update-tab-panel="settings"]')||document.querySelector('[data-view="settings"]');
  const valid=/^(x4-language|x4-theme|x4-sidebar-collapsed|x4-manager-(module-order|(columns|card-order|collapsed|favorite)-[a-z0-9-]+))$/;
  const row=document.createElement("div");
  row.className="card-body x4-preferences";
  const download=document.createElement("button"),upload=document.createElement("button"),file=document.createElement("input"),message=document.createElement("p");
  file.type="file";
  file.accept=".json";
  file.hidden=true;
  message.setAttribute("role","status");
  function labels(){
    const ru=document.documentElement.lang==="ru";
    download.textContent=ru?"Экспорт настроек интерфейса":"Export interface settings";
    upload.textContent=ru?"Импорт настроек интерфейса":"Import interface settings";
  }
  labels();
  new MutationObserver(labels).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  row.append(download,upload,file,message);
  panel.append(row);
  const maxBytes=256*1024;
  function validValue(key,value){
    if(!valid.test(key)||typeof value!=="string")return false;
    if(key==="x4-language")return /^[a-z]{2}$/.test(value);
    if(key==="x4-manager-module-order"||key.startsWith("x4-manager-card-order-")){
      try{
        const ids=JSON.parse(value);
        return Array.isArray(ids)&&ids.every(id=>typeof id==="string"&&/^[a-z0-9-]+$/.test(id));
      }catch{return false}
    }
    const options=key==="x4-theme"?["dark","light"]:key.startsWith("x4-manager-columns-")?["1","2"]:["true","false"];
    return options.includes(value);
  }
  download.onclick=()=>{
    const ru=document.documentElement.lang==="ru";
    message.textContent="";
    try{
      const values={};
      let skipped=0;
      for(const key of Object.keys(localStorage)){
        if(!valid.test(key))continue;
        const value=localStorage.getItem(key);
        if(validValue(key,value))values[key]=value;
        else skipped++;
      }
      const blob=new Blob([JSON.stringify({format:"x4-ui-1",values},null,2)],{type:"application/json"});
      if(blob.size>maxBytes){
        message.textContent=ru?"Файл настроек превышает 256 КиБ.":"The settings file exceeds 256 KiB.";
        return;
      }
      const link=document.createElement("a");
      const url=URL.createObjectURL(blob);
      try{
        link.href=url;
        link.download="x4-settings.json";
        link.click();
      }finally{setTimeout(()=>URL.revokeObjectURL(url),1000)}
      if(skipped){
        message.textContent=(ru?"Пропущено повреждённых настроек — ":"Invalid settings skipped — ")+skipped;
      }
    }catch{
      message.textContent=ru?"Не удалось экспортировать настройки":"Unable to export settings";
    }
  };
  upload.onclick=()=>file.click();
  file.onchange=async()=>{
    const ru=document.documentElement.lang==="ru";
    const previous=new Map();
    const written=[];
    try{
      const selected=file.files[0];
      if(!selected)return;
      if(selected.size>maxBytes)throw Error();
      const data=JSON.parse(await selected.text());
      if(data?.format!=="x4-ui-1" || !data.values || Array.isArray(data.values) || typeof data.values!=="object")throw Error();
      const supportedLanguages=new Set(Array.from(document.querySelectorAll("[data-language]"),x=>x.dataset.language));
      let keepLanguage=false;
      for(const [key,value] of Object.entries(data.values)){
        if(!validValue(key,value))throw Error();
        if(key==="x4-language"&&!supportedLanguages.has(value)){
          keepLanguage=true;
          continue;
        }
        previous.set(key,localStorage.getItem(key));
      }
      const question=keepLanguage
        ? (ru?"Язык из файла здесь недоступен. Применить остальные настройки и оставить текущий язык?":"The saved language is unavailable here. Apply the other settings and keep the current language?")
        : (ru?"Применить настройки интерфейса из файла?":"Apply interface settings from file?");
      if(!confirm(question))return;
      for(const key of previous.keys()){
        localStorage.setItem(key,data.values[key]);
        written.push(key);
      }
      location.reload();
    }catch{
      let rollbackFailed=false;
      for(const key of written.reverse()){
        try{
          const value=previous.get(key);
          if(value===null)localStorage.removeItem(key);
          else localStorage.setItem(key,value);
        }catch{rollbackFailed=true}
      }
      message.textContent=rollbackFailed
        ? (ru?"Импорт прерван. Браузер не смог вернуть часть настроек.":"Import interrupted. The browser could not restore some settings.")
        : (ru?"Не удалось применить настройки":"Unable to apply settings");
    }finally{file.value=""}
  };
})();

