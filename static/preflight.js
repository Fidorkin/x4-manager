(() => {
    const button=document.getElementById("preflight-refresh"), result=document.getElementById("preflight-result");
    let report=null, busy=false, error=false;
    function node(tag,value){const n=document.createElement(tag);n.textContent=value;return n;}
    function format(value){
        if(value===null||value===undefined)return t("unknown");
        if(typeof value==="boolean")return value?t("preflight_yes"):t("preflight_no");
        if(typeof value==="string")return t(value);
        if(typeof value==="object"){
            if("temperature" in value)return value.name+" · "+format(value.temperature)+"°C / "+format(value.target)+"°C · PWM "+format(value.power);
            return format(value.state)+" · "+format(value.count);
        }
        return String(value);
    }
    function render(){
        button.disabled=busy;result.replaceChildren();
        if(busy){result.append(node("p",t("loading")));return;}
        if(error){result.append(node("p",t("server_unavailable")));return;}
        if(!report)return;
        result.append(node("p",t(report.preliminary_passed?"preflight_passed":"preflight_blocked")));
        result.append(node("p",t("preflight_checked")+" "+report.checked_at));
        for(const c of report.checks){
            const row=document.createElement("div");row.className="data-row";
            row.append(node("span",t(c.key)),node("span",(c.ok?"✓ ":"✕ ")+format(c.detail)));
            row.lastChild.className=c.ok?"ok":"error";result.append(row);
        }
        for(const d of report.drafts)result.append(node("p",d.path+" — "+t(d.stale?"draft_stale":"draft_saved")));
    }
    button.onclick=async()=>{
        if(busy)return;busy=true;error=false;report=null;render();
        try{
            const r=await fetch("/api/configuration/preflight",{cache:"no-store"});
            if(r.status===401){location.replace("/login");return;}
            if(!r.ok)throw Error();report=await r.json();
        }catch{error=true;}finally{busy=false;render();}
    };
    document.addEventListener("languageChanged",render);
})();
