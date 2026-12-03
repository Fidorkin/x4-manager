(() => {
    const $=id=>document.getElementById(id);
    const button=$("loaded-check");if(!button)return;
    const result=$("loaded-result");
    let report=null,busy=false,message="";
    function node(tag,value){const n=document.createElement(tag);n.textContent=String(value??"");return n;}
    function row(key,value){const d=document.createElement("div");d.className="data-row";
        d.append(node("span",t(key)),node("span",value===null||value===undefined?t("unknown"):String(value)));result.append(d);}
    function render(){
        button.disabled=busy;$("loaded-status").textContent=message?t(message):"";
        result.replaceChildren();if(!report)return;
        row("status",t(report.state));row("restart_server_state",t(report.server_state));
        row("restart_config_sha",report.loaded_sha256);row("restart_sections",report.sections);
        row("restart_pending",report.save_config_pending===null?null:t(report.save_config_pending?"enabled":"disabled"));
        row("restart_warning_count",report.warning_count);
        if(report.state_message)row("message",report.state_message);
        for(const c of report.checks)row(c.key,t(c.ok?"simulation_pass":"system_update_review"));
        row("preflight_checked",report.checked_at);
        result.append(node("p",t("restart_limit")));
    }
    button.onclick=async()=>{
        if(busy)return;busy=true;message="loading";report=null;render();
        try{
            const r=await fetch("/api/configuration/loaded",{cache:"no-store"});
            if(r.status===401){location.replace("/login");return;}
            if(!r.ok)throw Error();
            report=await r.json();message=report.observation_passed?"restart_observation_pass":"system_update_review";
        }catch{message="server_unavailable";}
        finally{busy=false;render();}
    };
    document.addEventListener("languageChanged",render);
})();
