;(() => {
  const panel=document.querySelector('[data-view="settings"]');
  const valid=/^(x4-language|x4-theme|x4-sidebar-collapsed|x4-manager-(module-order|(columns|card-order|collapsed)-[a-z0-9-]+))$/;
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
  download.onclick=()=>{
    const values=Object.fromEntries(Object.keys(localStorage).filter(k=>valid.test(k)).map(k=>[k,localStorage.getItem(k)]));
    const a=document.createElement("a");
    a.href=URL.createObjectURL(new Blob([JSON.stringify({format:"x4-ui-1",values},null,2)],{type:"application/json"}));
    a.download="x4-settings.json";
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  };
  upload.onclick=()=>file.click();
  file.onchange=async()=>{
    const ru=document.documentElement.lang==="ru";
    const old=new Map();
    try{
      if(file.files[0].size>262144)throw Error();
      const data=JSON.parse(await file.files[0].text());
      if(data.format!=="x4-ui-1" || !data.values || Array.isArray(data.values) || typeof data.values!=="object")throw Error();
      for(const [k,v] of Object.entries(data.values)){
        if(!valid.test(k)||typeof v!=="string")throw Error();
        if(k.includes("order")){
          const ids=JSON.parse(v);
          if(!Array.isArray(ids)||ids.some(id=>typeof id!=="string"||!/^[a-z0-9-]+$/.test(id)))throw Error();
        }else if(!({ "x4-language":Array.from(document.querySelectorAll("[data-language]"),x=>x.dataset.language), "x4-theme":["dark","light"] }[k] || (k.includes("columns")?["1","2"]:["true","false"])).includes(v))throw Error();
        old.set(k,localStorage.getItem(k));
      }
      if(!confirm(ru?"Применить настройки интерфейса из файла?":"Apply interface settings from file?"))return;
      for(const [k,v] of Object.entries(data.values))localStorage.setItem(k,v);
      location.reload();
    }catch{
      for(const [k,v] of old)v===null?localStorage.removeItem(k):localStorage.setItem(k,v);
      message.textContent=ru?"Не удалось применить настройки":"Unable to apply settings";
    }finally{file.value=""}
  };
})();
