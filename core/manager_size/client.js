;(() => {
  const footer=document.querySelector("[data-manager-size]");
  if(!footer)return;
  const label=footer.querySelector("[data-manager-size-label]");
  const value=footer.querySelector("[data-manager-size-value]");
  let bytes=null,pending=false;
  function paint(){
    const ru=document.documentElement.lang==="ru";
    label.textContent=ru?"Размер Manager":"Manager size";
    if(!Number.isSafeInteger(bytes)||bytes<0){value.textContent="—";return}
    const units=ru?["Б","КБ","МБ","ГБ","ТБ"]:["B","kB","MB","GB","TB"];
    let size=bytes,index=0;
    while(size>=1000&&index<units.length-1){size/=1000;index++}
    value.textContent=size.toLocaleString(ru?"ru-RU":"en-US",{maximumFractionDigits:index?1:0})+" "+units[index];
  }
  async function poll(){
    if(pending||document.hidden)return;
    pending=true;
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),12000);
    try{
      const response=await fetch("/api/manager-size",{cache:"no-store",signal:controller.signal});
      if(!response.ok)throw Error("status");
      bytes=(await response.json()).bytes;
    }catch{bytes=null}
    finally{clearTimeout(timer);pending=false;paint()}
  }
  new MutationObserver(paint).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  document.addEventListener("visibilitychange",poll);
  paint();poll();
  setInterval(poll,60000);
})();
