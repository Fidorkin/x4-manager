(() => {
    const $=id=>document.getElementById(id);
    const enabled=$("feedback-enabled");if(!enabled)return;
    const automatic=$("feedback-automatic");
    const save=$("feedback-save"),send=$("feedback-send"),refresh=$("feedback-refresh"),
        report=$("feedback-report"),message=$("feedback-message"),consent=$("feedback-consent");
    let state=null,busy=false,status="",reportStatus="";
    function render(){
        if(automatic){automatic.disabled=busy||!state||!enabled.checked;if(!enabled.checked)automatic.checked=false;}
        enabled.disabled=busy||!state;save.disabled=busy||!state;
        send.disabled=busy||!state?.enabled||!state?.online||enabled.checked!==state.enabled;
        refresh.disabled=busy;
        report.disabled=busy||!state?.online||!consent.checked||message.value.trim().length<5;
        $("feedback-last").textContent=t("feedback_last")+": "+(state?.last_day||t("unknown"));
        $("feedback-status").textContent=status?t(status):"";
        $("feedback-report-status").textContent=reportStatus?t(reportStatus):"";
    }
    async function api(data){
        const r=await fetch("/api/feedback",data?{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:JSON.stringify(data)}:{cache:"no-store"});
        if(r.status===401){location.replace("/login");throw Error("forbidden");}
        const d=await r.json();if(!r.ok)throw Error(d.error||"feedback_delivery_unknown");return d;
    }
    async function run(action){
        if(busy)return;busy=true;
        const isReport=action==="report";if(isReport)reportStatus="loading";else status="loading";render();
        try{
            if(action==="report"){
                await api({action,message:message.value,consent:consent.checked});
                message.value="";consent.checked=false;reportStatus="feedback_sent";
            }else if(action==="settings"){
                state=await api({action,enabled:enabled.checked,consent:enabled.checked,automatic:!!automatic?.checked&&enabled.checked});
                enabled.checked=state.enabled;if(automatic)automatic.checked=state.automatic===true;status="feedback_saved";
            }else if(action==="heartbeat"){
                state=await api({action,consent:true});
                status=state.already_sent?"feedback_already":state.recorded?"feedback_sent":"feedback_not_recorded";
            }else{
                state=await api();enabled.checked=state.enabled;if(automatic)automatic.checked=state.automatic===true;status="";
            }
        }catch(e){
            const key=e.message in translations?e.message:"feedback_delivery_unknown";
            if(isReport)reportStatus=key;else status=key;
        }finally{busy=false;render();}
    }
    refresh.onclick=()=>run("refresh");save.onclick=()=>run("settings");
    send.onclick=()=>{if(confirm(t("feedback_send_question")))run("heartbeat");};
    report.onclick=()=>{if(confirm(t("feedback_report_question")))run("report");};
    enabled.onchange=consent.onchange=message.oninput=render;
    document.addEventListener("languageChanged",render);
    document.addEventListener("x4-settings-changed",event=>{
        if(state&&typeof event.detail?.online==="boolean"){state={...state,online:event.detail.online};render();}
    });
    document.addEventListener("x4-feedback-changed",event=>{
        if(typeof event.detail?.enabled==="boolean"){state=event.detail;enabled.checked=state.enabled;if(automatic)automatic.checked=state.automatic===true;render();}
    });
    // Shared header updates the persisted mode and consent.
    run("refresh");
})();
