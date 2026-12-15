;(() => {
  const panel=document.querySelector('[data-view="settings"]');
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
    const previous=new Map();
    const written=[];
    try{
      const selected=file.files[0];
      if(!selected)return;
      if(selected.size>262144)throw Error();
      const data=JSON.parse(await selected.text());
      if(data?.format!=="x4-ui-1" || !data.values || Array.isArray(data.values) || typeof data.values!=="object")throw Error();
      const supportedLanguages=new Set(Array.from(document.querySelectorAll("[data-language]"),x=>x.dataset.language));
      let keepLanguage=false;
      for(const [key,value] of Object.entries(data.values)){
        if(!valid.test(key)||typeof value!=="string")throw Error();
        if(key==="x4-language"){
          if(!/^[a-z]{2}$/.test(value))throw Error();
          if(!supportedLanguages.has(value)){
            keepLanguage=true;
            continue;
          }
        }else if(key==="x4-manager-module-order"||key.startsWith("x4-manager-card-order-")){
          const ids=JSON.parse(value);
          if(!Array.isArray(ids)||ids.some(id=>typeof id!=="string"||!/^[a-z0-9-]+$/.test(id)))throw Error();
        }else{
          const options=key==="x4-theme"?["dark","light"]:key.startsWith("x4-manager-columns-")?["1","2"]:["true","false"];
          if(!options.includes(value))throw Error();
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

;(() => {
  const labels=/*favorite-labels*/null;
  const editor=document.getElementById("card-order-list");
  const home=document.querySelector('.page[data-view="home"]');
  const panel=document.createElement("nav");
  panel.className="x4-favorites";
  home.prepend(panel);
  const cards=new Map(Array.from(document.querySelectorAll("article.card[data-order-id]"),card=>[card.dataset.orderId,card]));
  const prefix="x4-manager-favorite-";
  const session=new Map();
  function saved(id){
    if(session.has(id))return session.get(id);
    try{return localStorage.getItem(prefix+id)==="true"}catch{return false}
  }
  function render(){
    const t=labels[document.documentElement.lang]||labels.en;
    const links=[];
    for(const [id,card] of cards){
      if(!saved(id)||card.hidden)continue;
      const title=card.querySelector("h2").textContent.trim();
      if(!title)continue;
      const view=card.closest(".page").dataset.view;
      const link=document.createElement("a");
      link.textContent=title;
      link.href="#"+view;
      link.onclick=event=>{
        if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
        event.preventDefault();
        const focus=()=>{
          card.tabIndex=-1;
          card.focus({preventScroll:true});
          card.scrollIntoView({block:"center"});
        };
        if(location.hash==="#"+view)focus();
        else{
          window.addEventListener("hashchange",focus,{once:true});
          location.hash="#"+view;
        }
      };
      links.push(link);
    }
    const heading=document.createElement("strong");
    heading.textContent=t.favorites;
    panel.setAttribute("aria-label",t.favorites);
    panel.hidden=!links.length;
    panel.replaceChildren(heading,...links);
    for(const row of editor.querySelectorAll(".order-item[data-order-id]")){
      const id=row.dataset.orderId;
      if(!cards.has(id))continue;
      let star=row.querySelector(".x4-star");
      if(!star){
        star=document.createElement("button");
        star.type="button";
        star.className="x4-star";
        star.onclick=()=>{
          const next=!saved(id);
          try{localStorage.setItem(prefix+id,String(next));session.delete(id)}
          catch{session.set(id,next)}
          render();
        };
        row.querySelector(".order-controls").prepend(star);
      }
      const on=saved(id);
      star.textContent=on?"★":"☆";
      star.title=(on?t.unfavorite:t.favorite)+" · "+cards.get(id).querySelector("h2").textContent;
      star.setAttribute("aria-label",star.title);
      star.setAttribute("aria-pressed",String(on));
    }
  }
  const changes=new MutationObserver(render);
  changes.observe(editor,{childList:true});
  changes.observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  for(const card of cards.values()){
    changes.observe(card.querySelector("h2"),{childList:true,subtree:true,characterData:true});
    changes.observe(card,{attributes:true,attributeFilter:["hidden"]});
  }
  window.addEventListener("storage",render);
  render();
})();
