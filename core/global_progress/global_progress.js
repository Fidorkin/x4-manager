;(() => {
  if(typeof window==="undefined"||typeof document==="undefined"||!window.fetch)return;
  const original=window.fetch.bind(window);
  let pending=0,started=0,finished=0,stages=0,level=0,timer;
  function paint(){
    const brand=document.querySelector(".brand-row");
    if(!brand)return;
    let bar=brand.querySelector(".x4-global-progress");
    if(!bar){
      bar=document.createElement("span");bar.className="x4-global-progress";
      bar.setAttribute("role","progressbar");bar.hidden=true;brand.append(bar);
    }
    const active=pending>0||document.documentElement.classList.contains("x4-catalog-pending")||!!document.querySelector(".x4-operation-button.busy,.rdp-check.busy");
    if(active){
      clearTimeout(timer);
      bar.hidden=false;
      level=Math.max(level,Math.min(92,8+84*(finished+stages)/(Math.max(started,finished)+stages+1)));
      bar.style.setProperty("--x4-progress",level+"%");
    }else if(!bar.hidden){
      bar.style.setProperty("--x4-progress","100%");
      clearTimeout(timer);
      timer=setTimeout(()=>{bar.hidden=true;level=started=finished=stages=0;bar.style.setProperty("--x4-progress","0%");},250);
    }
    bar.setAttribute("aria-label",document.documentElement.lang==="ru"?"Выполняется операция":"Operation in progress");
  }
  window.fetch=async (...args)=>{
    const url=typeof args[0]==="string"?args[0]:args[0]?.url;
    if(!url||!(/^(?:\/api\/|https?:\/\/)/.test(url)))return original(...args);
    pending++;started++;paint();
    try{
      const response=await original(...args);
      // Track body decoding as well as the response headers.
      for(const method of ["json","text","blob","arrayBuffer","formData"]){
        if(typeof response[method]!=="function")continue;
        const read=response[method].bind(response);
        response[method]=async (...params)=>{
          pending++;started++;paint();
          try{return await read(...params);}finally{pending--;finished++;paint();}
        };
      }
      return response;
    }finally{pending--;finished++;paint();}
  };
  document.addEventListener("x4-progress-stage",()=>{stages++;paint();});
  const start=()=>{
    paint();
    new MutationObserver(paint).observe(document.documentElement,{subtree:true,attributes:true,attributeFilter:["class"]});
  };
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",start,{once:true});else start();
})();
