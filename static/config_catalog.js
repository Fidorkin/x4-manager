(() => {
    const $=id=>document.getElementById(id);
    const local=$("catalog-local"),online=$("catalog-online"),next=$("catalog-next"),box=$("catalog-result");
    let busy=false,report=null,message="";
    function node(tag,value){const n=document.createElement(tag);n.textContent=String(value??"");return n;}
    function render(){
        local.disabled=online.disabled=next.disabled=busy;
        next.hidden=!(report?.source==="online"&&report.before!==null);
        $("catalog-status").textContent=message?t(message):"";
        box.replaceChildren();if(!report)return;
        if(report.source==="online"&&report.enabled===false){box.append(node("p",t("updates_disabled")));return;}
        if(report.damaged)box.append(node("p",t("catalog_damaged")+": "+report.damaged));
        for(const group of report.groups){
            if(report.source==="online"&&group.model!==report.model)continue;
            const section=document.createElement("section");section.append(node("h3",group.model==="x4-pro"?"Sidewinder X4 Pro":"Sidewinder X4 Plus"));
            for(const edition of group.editions){
                section.append(node("h4",t("catalog_"+edition.edition)));
                if(!edition.items.length){section.append(node("p",t("no_items")));continue;}
                for(const pkg of edition.items){
                    const item=document.createElement("div");item.className="package-row";
                    item.append(node("p",pkg.name),node("p",t("version")+": "+pkg.version+" · "+t("catalog_release")+": "+pkg.release_version),
                        node("p",t("catalog_"+pkg.category)+" · "+pkg.size_bytes+" B"),
                        node("p",t("catalog_edition_"+pkg.edition_source)),
                        node("p","SHA-256: "+pkg.sha256),node("p",pkg.description));
                    if(pkg.source==="local"){
                        item.append(node("p",t(pkg.size_ok?"catalog_size_ok":"package_integrity")));
                        const b=node("button",t("package_inspect"));b.className="action-button";b.type="button";b.disabled=busy||!pkg.size_ok;
                        b.onclick=()=>window.inspectPackage(pkg.local_key);item.append(b);
                    }else{
                        const a=node("a",t("catalog_open_updates"));a.href="/updates";item.append(a);
                    }
                    section.append(item);
                }
            }
            box.append(section);
        }
    }
    async function read(remote=false,before=null){
        if(busy)return;busy=true;message="loading";report=null;render();
        try{
            const r=await fetch("/api/packages/catalog",remote?{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:JSON.stringify({before})}:{cache:"no-store"});
            if(r.status===401){location.replace("/login");return;}
            const d=await r.json();if(!r.ok)throw Error(d.error||"server_unavailable");
            report=d;message=remote?"catalog_online":"catalog_local";
        }catch(e){message=e.message in translations?e.message:"server_unavailable";}
        finally{busy=false;render();}
    }
    local.onclick=()=>read();online.onclick=()=>read(true);
    next.onclick=()=>{if(report?.before!==null&&report?.before!==undefined)read(true,report.before);};
    document.addEventListener("languageChanged",render);
})();
