(() => {
    const $=id=>document.getElementById(id);
    const button=$("system-update-read");if(!button)return;
    const result=$("system-update-result");
    let report=null,busy=false,error=false;
    const labels={system:"operating_system",klipper:"Klipper",moonraker:"Moonraker",fluidd:"Fluidd"};
    function node(tag,value){const n=document.createElement(tag);n.textContent=String(value??"");return n;}
    function val(value){return value===null||value===undefined?t("unknown"):typeof value==="boolean"?t(value?"preflight_yes":"preflight_no"):String(value);}
    function row(box,key,value){const div=document.createElement("div");div.className="data-row";div.append(node("span",t(key)),node("span",val(value)));box.append(div);}
    function render(){
        button.disabled=busy;$("system-update-status").textContent=t(error?"server_unavailable":busy?"loading":report?"system_update_cached":"");
        result.replaceChildren();if(!report)return;
        row(result,"X4 Manager",report.manager_version);row(result,"kernel",report.kernel);
        row(result,"system_update_component",report.component);row(result,"system_update_status_available",report.status_available);
        row(result,"system_update_in_progress",report.busy);row(result,"preflight_checked",report.checked_at);
        for(const item of report.items){
            const card=document.createElement("section");card.append(node("h3",t(labels[item.name])));
            row(card,"status",t(item.state));row(card,"system_update_installed",item.installed);
            if(item.name==="system"){
                row(card,"system_update_package_count",item.package_count);
                if(item.packages.length){const details=document.createElement("details");details.append(node("summary",t("system_update_package_list")));
                    for(const name of item.packages)details.append(node("p",name));
                    if(item.package_list_truncated)details.append(node("p",t("system_update_truncated")));
                    card.append(details);}
            }else{
                row(card,"system_update_cached_version",item.cached_version);row(card,"system_update_cached_remote",item.cached_remote);
                row(card,"system_update_channel",item.channel);row(card,"system_update_valid",item.valid);
                row(card,"system_update_dirty",item.dirty);
            }
            for(const msg of [...(item.warnings||[]),...(item.anomalies||[])])card.append(node("p",msg));
            result.append(card);
        }
    }
    button.onclick=async()=>{
        if(busy)return;busy=true;error=false;report=null;render();
        try{const r=await fetch("/api/system/updates",{cache:"no-store"});
            if(r.status===401){location.replace("/login");return;}
            if(!r.ok)throw Error();report=await r.json();
        }catch{error=true;}finally{busy=false;render();}
    };
    document.addEventListener("languageChanged",render);
})();
