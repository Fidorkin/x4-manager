// Shared progress UI for explicit asynchronous actions; no simulated percentages.
function x4BeginOperation(button, stage, busyLabel) {
  if(!button||typeof document==="undefined")return {set(){},finish(){}};
  const task=typeof x4StartProgress==="function"?x4StartProgress():null;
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
    set(value){if(phase.textContent!==value)task?.step();phase.textContent=value;},
    finish(){task?.finish();phase.remove();button.classList.remove("x4-operation-button","busy");button.removeAttribute("aria-busy");button.textContent=text;button.disabled=wasDisabled;}
  };
}
async function x4ReadProgress(response,onStage) {
  if(!response.headers?.get("Content-Type")?.includes("application/x-ndjson")||!response.body)return response.json();
  const reader=response.body.getReader(),decoder=new TextDecoder();
  let buffer="",outcome,complete=false;
  const line=value=>{
    if(!value)return;const event=JSON.parse(value);
    if(typeof event.stage==="string"){onStage(event.stage);}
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


// Non-blocking, keyboard accessible warning shared by core operations.
function x4ShowWarning(message) {
  const dialog=document.createElement("dialog");
  dialog.className="version-dialog";
  const text=document.createElement("p");text.textContent=String(message);
  const close=document.createElement("button");close.type="button";close.className="secondary-button";
  close.textContent=document.documentElement.lang==="ru"?"Закрыть":"Close";
  const focus=document.activeElement;
  close.onclick=()=>dialog.close();
  dialog.addEventListener("close",()=>{dialog.remove();focus?.focus?.()},{once:true});
  dialog.append(text,close);document.body.append(dialog);dialog.showModal();
}
