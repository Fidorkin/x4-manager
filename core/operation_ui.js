// Shared progress UI for explicit asynchronous actions; no simulated percentages.
function x4BeginOperation(button, stage, busyLabel) {
  if(!button||typeof document==="undefined")return {set(){},finish(){}};
  const text=button.textContent,wasDisabled=button.disabled;
  const phase=document.createElement("span");
  phase.className="x4-operation-stage";
  phase.setAttribute("role","status");phase.setAttribute("aria-live","polite");
  phase.textContent=stage;
  button.classList.add("x4-operation-button","busy");
  button.setAttribute("aria-busy","true");button.disabled=true;
  button.textContent=busyLabel;
  button.after(phase);
  return {
    set(value){phase.textContent=value;},
    finish(){phase.remove();button.classList.remove("x4-operation-button","busy");button.removeAttribute("aria-busy");button.textContent=text;button.disabled=wasDisabled;}
  };
}
async function x4ReadProgress(response,onStage) {
  if(!response.headers?.get("Content-Type")?.includes("application/x-ndjson")||!response.body)return response.json();
  const reader=response.body.getReader(),decoder=new TextDecoder();
  let buffer="",outcome,complete=false;
  const line=value=>{
    if(!value)return;const event=JSON.parse(value);
    if(typeof event.stage==="string")onStage(event.stage);
    if(Object.prototype.hasOwnProperty.call(event,"result")){complete=true;outcome=event.result;}
  };
  try{
    for(;;){
      const {value,done}=await reader.read();
      buffer+=decoder.decode(value,{stream:!done});
      const lines=buffer.split("\n");buffer=lines.pop();
      for(const entry of lines)line(entry);
      if(buffer.length>65536)throw Error("invalid_progress");
      if(done){line(buffer);break;}
    }
    if(!complete)throw Error("incomplete_progress");
    return outcome;
  }finally{reader.releaseLock();}
}

;(() => {
  if(typeof window==="undefined"||typeof document==="undefined"||!window.fetch)return;
  const original=window.fetch.bind(window);
  let pending=0;
  function paint(){
    const brand=document.querySelector(".brand-row");
    if(!brand)return;
    let bar=brand.querySelector(".x4-global-progress");
    if(!bar){
      bar=document.createElement("span");bar.className="x4-global-progress";
      bar.setAttribute("role","progressbar");brand.append(bar);
    }
    const active=pending>0||document.documentElement.classList.contains("x4-catalog-pending")||!!document.querySelector(".x4-operation-button.busy,.rdp-check.busy");
    bar.hidden=!active;
    bar.setAttribute("aria-label",document.documentElement.lang==="ru"?"Выполняется операция":"Operation in progress");
  }
  window.fetch=async (...args)=>{
    const url=typeof args[0]==="string"?args[0]:args[0]?.url;
    if(!url||!(/^(?:\/api\/|https?:\/\/)/.test(url)))return original(...args);
    pending++;paint();
    try{
      const response=await original(...args);
      // Track body decoding as well as the response headers.
      for(const method of ["json","text","blob","arrayBuffer","formData"]){
        if(typeof response[method]!=="function")continue;
        const read=response[method].bind(response);
        response[method]=async (...params)=>{
          pending++;paint();
          try{return await read(...params);}finally{pending--;paint();}
        };
      }
      return response;
    }finally{pending--;paint();}
  };
  const start=()=>{
    paint();
    new MutationObserver(paint).observe(document.documentElement,{subtree:true,attributes:true,attributeFilter:["class"]});
  };
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",start,{once:true});else start();
})();
