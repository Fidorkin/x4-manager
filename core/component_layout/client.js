/* Keep the maintenance card alive while the user changes several components.
 * The verified shell is rebuilt once on navigation, not after every toggle. */
;(() => {
  let dirty=false,generation=0;
  window.X4MaintenanceLayoutChanged=async rows=>{
    dirty=true;const epoch=++generation;
    const nav=document.getElementById("main-nav");
    if(!nav)return;
    // Existing entries can be hidden or restored immediately. The next view
    // must use the freshly rendered, verified shell, not stale card scripts.
    const modules=new Map(rows.filter(r=>r.kind==="module").map(r=>[r.id,r]));
    const all=[...nav.querySelectorAll(".nav-module[data-module]")];
    for(const node of all){
      const row=modules.get("x4.module."+node.dataset.module);
      if(row){node.hidden=!row.enabled;node.style.display=row.enabled?"":"none";}
    }
    try{
      const response=await fetch("/",{cache:"no-store"});
      if(!response.ok)return;
      const next=new DOMParser().parseFromString(await response.text(),"text/html");
      if(!dirty||epoch!==generation)return;
      for(const node of next.querySelectorAll("#main-nav .nav-module[data-module]")){
        if(!all.some(old=>old.dataset.module===node.dataset.module))nav.append(document.importNode(node,true));
      }
    }catch(_){}
  };
  window.X4MaintenanceLayoutDirty=()=>dirty;
  function reload(){
    try{sessionStorage.setItem("x4-layout-refresh","1");}catch(_){}
    dirty=false;
    location.reload();
  }
  document.addEventListener("click",event=>{
    const link=event.target.closest?.("#main-nav a[data-page]");
    if(!dirty||!link||link.dataset.page==="settings"||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
    event.preventDefault();event.stopImmediatePropagation();
    history.replaceState(null,"",link.getAttribute("href"));
    reload();
  },true);
  window.addEventListener("hashchange",()=>{
    if(dirty&&location.hash!=="#settings")reload();
  });
})();
