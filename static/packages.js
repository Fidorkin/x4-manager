(() => {
    const $ = id => document.getElementById(id);
    const list = $("packages-list"), refresh = $("packages-refresh");
    let items = [], busy = false, message = "loading", verified = null;
    function node(tag, value) {const n = document.createElement(tag); n.textContent = String(value ?? "");return n;}
    function status(key) {message=key;$("packages-status").textContent=t(key);}
    function render() {
        refresh.disabled=busy; list.replaceChildren();
        if (!items.length) list.append(node("p",t("no_items")));
        for (const item of items) {
            const box=document.createElement("section"),pkg=item.package;
            box.append(node("h2",pkg?.name || item.key),node("p",pkg ? item.model+" · "+item.release_version+" · "+pkg.size_bytes+" B" : t("package_integrity")));
            if (pkg) box.append(node("p","SHA-256: "+pkg.sha256));
            box.append(node("p",verified===item.key?t("package_verified"):item.size_ok?t("package_staged"):t("package_integrity")));
            if(pkg){
                const d=item.distribution;
                box.append(node("p",t(d?.invalid?"package_status_invalid":d?.revoked?"package_revoked":d?.last?"package_status_"+d.last.status:"package_status_not_checked")));
                if(d?.last)box.append(node("p",d.last.checked_at));
                if(d?.history?.length){
                    const details=document.createElement("details");details.append(node("summary",t("package_status_history")));
                    for(const row of d.history)details.append(node("p",row.checked_at+" — "+t("package_status_"+row.status)));
                    box.append(details);
                }
                const check=node("button",t("package_status_check"));check.type="button";check.className="action-button";check.disabled=busy;
                check.onclick=()=>run("status",item.key);box.append(check);
            }
            for (const action of ["verify","delete"]) {
                const b=node("button",t(action==="verify"?"package_verify":"package_delete"));
                b.type="button";b.className="action-button";b.disabled=busy||(action==="verify"&&item.damaged);
                b.onclick=()=>{if(action==="delete"&&!confirm(t("package_delete_question")))return;run(action,item.key);};
                box.append(b);
            }
            if(pkg && ["configs","macros"].includes(pkg.category) && /\.(cfg|zip)$/i.test(pkg.name)){
                const b=node("button",t("package_inspect"));b.type="button";b.className="action-button";b.disabled=busy||!item.size_ok;
                b.onclick=()=>window.inspectPackage(item.key);box.append(b);
            }
            if(pkg && pkg.category==="other" && /^x4-manager-\d+\.\d+\.\d+\.zip$/.test(pkg.name)){
                const b=node("button",t("manager_inspect"));b.type="button";b.className="action-button";b.disabled=busy||!item.size_ok;
                b.onclick=()=>window.inspectManagerBundle(item.key);box.append(b);
            }
            list.append(box);
        }
    }
    async function api(data) {
        const response=await fetch("/api/packages",data?{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:JSON.stringify(data)}:{cache:"no-store"});
        if(response.status===401){location.replace("/login");throw Error("forbidden");}
        const d=await response.json();if(!response.ok)throw Error(d.error||"server_unavailable");return d;
    }
    async function run(action,key) {
        if(busy)return;busy=true;verified=null;render();status("loading");
        try{
            if(action==="status"){
                const response=await fetch("/api/packages/status",{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:JSON.stringify({key})});
                if(response.status===401){location.replace("/login");return;}
                const data=await response.json();if(!response.ok)throw Error(data.error||"server_unavailable");
            }else if(action){const d=await api({action,key});if(d.verified)verified=key;}
            items=(await api()).items;status(verified?"package_verified":"package_ready");
        }catch(e){status(e.message in translations?e.message:"server_unavailable");}
        finally{busy=false;render();}
    }
    refresh.onclick=()=>run();
    document.addEventListener("languageChanged",()=>{status(message);render();});
    initLanguage().then(()=>run()).catch(()=>status("server_unavailable"));
})();
