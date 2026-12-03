(() => {
    const $=id=>document.getElementById(id),button=$("maintenance-check"),result=$("maintenance-result");
    let report=null,busy=false,message="";
    const links={maintenance_identity:["/hardware","hardware"],maintenance_runtime:["/configuration","configuration"],
        maintenance_configuration:["/configuration","configuration"],restart_title:["/configuration","configuration"],
        system_update_title:["/updates","updates"],maintenance_storage:["/diagnostics","diagnostics"]};
    const labels={system:"operating_system",klipper:"Klipper",moonraker:"Moonraker",fluidd:"Fluidd"};
    function node(tag,value){const n=document.createElement(tag);n.textContent=String(value??"");return n;}
    function detail(value){
        if(value===null||value===undefined)return "";
        if(typeof value==="string")return t(value);
        if(typeof value==="boolean")return String(value);
        if(typeof value==="number")return String(value);
        if(typeof value==="object"){
            if("temperature" in value)return [value.name,value.temperature===null?t("unknown"):value.temperature+" °C",
                "target: "+(value.target??t("unknown")),"power: "+(value.power??t("unknown"))].join(" · ");
            if("count" in value)return t(value.state||"unknown")+" · "+(value.count??t("unknown"));
        }
        return "";
    }
    function render(){
        button.disabled=busy;$("maintenance-status").textContent=message?t(message):"";
        result.replaceChildren();if(!report)return;
        result.append(node("p",t("model")+": "+(report.model||t("unknown"))),
            node("p",t("preflight_checked")+": "+report.checked_at),
            node("p",t("maintenance_review_count")+": "+report.review_count));
        for(const group of report.groups){
            const card=document.createElement("section");card.append(node("h2",t(group.key)));
            for(const check of group.checks){
                const row=document.createElement("div");row.className="data-row";
                const label=node("span",t(labels[check.key]||check.key));
                const value=node("span",t(check.status)+(detail(check.detail)?" — "+detail(check.detail):""));
                value.className=check.status==="maintenance_pass"?"ok":check.status==="maintenance_review"?"error":"inactive";
                row.append(label,value);card.append(row);
            }
            const target=links[group.key];
            if(target){const link=node("a",t(target[1]));link.href=target[0];link.style.color="var(--accent)";card.append(link);}
            result.append(card);
        }
    }
    button.onclick=async()=>{
        if(busy)return;busy=true;message="loading";report=null;render();
        try{
            const r=await fetch("/api/maintenance",{cache:"no-store"});
            if(r.status===401){location.replace("/login");return;}
            if(!r.ok)throw Error();
            report=await r.json();message=report.observation_passed?"maintenance_observed":"maintenance_review";
        }catch{message="server_unavailable";}
        finally{busy=false;render();}
    };
    document.addEventListener("languageChanged",render);
    initLanguage().catch(()=>{});
})();
