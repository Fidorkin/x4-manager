(() => {
  if(document.body.classList.contains('demo-removed'))return;

  const key="x4-demo-visits-v1",endpoint="https://x4-api.fidorkin.workers.dev/v1/demo-visit";
  const ru=()=>document.documentElement.lang!=="en";
  let state;
  try{state=JSON.parse(localStorage.getItem(key)||"null");}catch{return;}
  const save=()=>{try{localStorage.setItem(key,JSON.stringify(state));return true;}catch{return false;}};
  const box=document.createElement("section"),label=document.createElement("p"),yes=document.createElement("button"),no=document.createElement("button");
  box.className="demo-banner";yes.type=no.type="button";yes.className=no.className="action-button";
  box.append(label,yes,no);
  const mount=()=>{if(location.pathname==="/"||location.pathname==="/index.html"){const main=document.querySelector("main");if(main&&!box.isConnected)main.append(box);}};
  mount();document.addEventListener("DOMContentLoaded",mount);document.addEventListener("languageChanged",()=>queueMicrotask(mount));
  function render(){
    label.textContent=state?.consent===true?(ru()?"Статистика демо: разрешена.":"Demo analytics: allowed."):(ru()?"Разрешить подсчёт посещений? Случайный ID браузера и визита хранятся для статистики за всё время.":"Allow visit counting? Random browser and visit IDs are retained for lifetime statistics.");
    yes.textContent=ru()?"Разрешить":"Allow";no.textContent=state?.consent===true?(ru()?"Отозвать согласие":"Withdraw consent"):(ru()?"Не разрешать":"Decline");
    yes.hidden=state?.consent===true;
  }
  async function record(){
    if(state?.consent!==true)return;
    const now=Date.now();
    if(!state.visit||!Number.isFinite(state.last)||now-state.last>=1800000){state.visit=crypto.randomUUID();state.sent=false;}
    state.last=now;if(!save()||state.sent)return;
    const id=state.visit;
    try{
      const response=await fetch(endpoint,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({consent:true,browser_id:state.browser,visit_id:id}),credentials:"omit",referrerPolicy:"no-referrer"});
      if(response.ok&&(await response.json()).ok===true&&state?.consent===true&&state.visit===id){state.sent=true;save();}
    }catch{}
  }
  yes.onclick=()=>{state={consent:true,browser:crypto.randomUUID()};if(save()){render();void record();}};
  no.onclick=()=>{state={consent:false};save();render();};
  document.addEventListener("languageChanged",render);
  render();void record();
})();
