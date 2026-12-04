(() => {
    const $=id=>document.getElementById(id);
    const panel=$("package-import-panel"), member=$("package-member"), target=$("package-target");
    const preview=$("package-preview"), importButton=$("package-import"), close=$("package-close");
    let info=null, plan=null, busy=false, message="";
    function status(key){message=key;$("package-import-status").textContent=key?t(key):"";}
    function bundleSummary(){
        const b=info?.bundle;
        $("package-bundle-summary").textContent=!b?"":b.manifest_verified?t("config_bundle_verified")+" · "+b.model+" · "+t("catalog_"+b.edition)+" · "+b.version+" · "+b.file_count+" "+t("config_bundle_files"):t("config_bundle_legacy");
    }
    function sync(){
        bundleSummary();
        member.disabled=target.disabled=close.disabled=busy;
        preview.disabled=busy||!info||!member.value||!target.value;
        importButton.disabled=busy||!plan?.can_import;
    }
    function reset(){plan=null;$("package-preview-text").textContent="";$("package-preview-diff").textContent="";sync();}
    function option(list,value,label){const n=document.createElement("option");n.value=value;n.textContent=label;list.append(n);}
    async function api(data){
        const r=await fetch("/api/packages/import",{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:JSON.stringify(data)});
        if(r.status===401){location.replace("/login");throw Error("forbidden");}
        const d=await r.json();if(!r.ok)throw Error(d.error||"server_unavailable");return d;
    }
    async function run(fn){
        if(busy)return;busy=true;sync();status("loading");
        try{await fn();}catch(e){reset();status(e.message in translations?e.message:"server_unavailable");}
        finally{busy=false;sync();}
    }
    function selectTarget(){
        target.value=info?.targets.includes(member.value)?member.value:"";
        reset();
    }
    window.inspectPackage=key=>run(async()=>{
        panel.hidden=false;info=null;member.replaceChildren();target.replaceChildren();reset();
        info=await api({action:"inspect",key});
        for(const m of info.members)option(member,m.path,m.path+" · "+m.size+" B");
        option(target,"","—");
        for(const p of info.targets)option(target,p,p);
        selectTarget();status("package_inspect");
    });
    member.onchange=selectTarget;target.onchange=reset;
    preview.onclick=()=>run(async()=>{
        reset();
        plan=await api({action:"preview",key:info.key,member:member.value,target:target.value});
        $("package-preview-text").textContent=plan.text;
        $("package-preview-diff").textContent=plan.diff===null?t("diff_limit"):plan.diff||t("diff_empty");
        status(plan.import_blocker|| (plan.has_draft?"import_conflict":plan.can_import?"package_preview":"diff_empty"));
    });
    importButton.onclick=()=>{if(!plan?.can_import||!confirm(t("package_import_question")))return;
        run(async()=>{
            await api({action:"import",key:plan.key,member:plan.member,target:plan.target,token:plan.token,confirm:true});
            reset();status("package_imported");
        });
    };
    close.onclick=()=>{if(!busy){panel.hidden=true;info=null;reset();}};
    document.addEventListener("languageChanged",()=>{status(message);bundleSummary();});
})();
