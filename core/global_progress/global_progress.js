// One handle per foreground operation. Polling never acquires a handle.
const x4StartProgress=(()=>{
  let active=0,steps=0,hideTimer;
  function paint(value){
    const brand=document.querySelector(".brand-row");
    if(!brand)return;
    let bar=brand.querySelector(".x4-global-progress");
    if(!bar){
      bar=document.createElement("span");
      bar.className="x4-global-progress";
      bar.setAttribute("role","progressbar");
      brand.append(bar);
    }
    bar.hidden=value===0;
    bar.setAttribute("aria-label",document.documentElement.lang==="ru"?"Выполняется операция":"Operation in progress");
    bar.setAttribute("aria-valuenow",String(value));
    bar.style.setProperty("--x4-progress",value+"%");
  }
  function advance(){
    steps++;
    paint(8+88*steps/(steps+3));
  }
  return ()=>{
    if(active++===0){
      clearTimeout(hideTimer);
      steps=0;
      paint(8);
    }
    let done=false;
    return {
      step(){if(!done)advance();},
      finish(){
        if(done)return;
        done=true;
        if(--active){advance();return;}
        paint(100);
        hideTimer=setTimeout(()=>paint(0),220);
      }
    };
  };
})();
