(() => {
    const $=id=>document.getElementById(id),refresh=$("versions-read");
    if(!refresh)return;
    const select=$("versions-package"),compare=$("versions-compare"),box=$("versions-current"),result=$("versions-result");
    let info=null,report=null,busy=false,message="";
    function node(tag,value){const n=document.createElement(tag);n.textContent=String(value??"");return n;}
    function row(parent,key,value){const line=document.createElement("div");line.className="data-row";line.append(node("span",t(key)),node("span",value??t("unknown")));parent.append(line);}
    function render(){
        refresh.disabled=select.disabled=busy;compare.disabled=busy||!select.value;
        $("versions-status").textContent=message?t(message):"";
        box.replaceChildren();result.replaceChildren();
        const previous=select.value;
        select.replaceChildren(node("option",t("versions_select_package")));
        select.options[0].value="";
        if(info){
            row(box,"model",info.model||t("unknown"));row(box,"X4 Manager",info.manager_version);
            row(box,"versions_cfg",info.configuration_version);row(box,"versions_macros",info.macros_version);
            row(box,"versions_firmware",info.firmware_package_version);row(box,"versions_display",info.display_package_version);
            for(const p of info.candidates){const o=node("option",p.name+" · "+p.version);o.value=p.key;select.append(o);}
        }
        if([...select.options].some(o=>o.value===previous))select.value=previous;
        compare.disabled=busy||!select.value;
        if(!report)return;
        row(result,"versions_package",report.name);row(result,"version",report.version);
        row(result,"status",t(report.outcome));row(result,"preflight_checked",report.checked_at);
        if(report.revoked)result.append(node("p",t("package_revoked")));
        if(!report.manifest_verified)result.append(node("p",t("config_bundle_legacy")));
        for(const file of report.files)row(result,file.path,t(file.state));
    }
    async function run(key=null){
        if(busy)return;busy=true;message="loading";report=null;render();
        try{
            const r=await fetch("/api/versions",key?{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:JSON.stringify({key})}:{cache:"no-store"});
            if(r.status===401){location.replace("/login");return;}
            const data=await r.json();if(!r.ok)throw Error(data.error||"server_unavailable");
            if(key)report=data;else info=data;message="";
        }catch(e){if(!key)info=null;message=e.message in translations?e.message:"server_unavailable";}
        finally{busy=false;render();}
    }
    refresh.onclick=()=>run();compare.onclick=()=>{if(select.value)run(select.value);};
    select.onchange=()=>{report=null;render();};
    document.addEventListener("languageChanged",render);
})();
