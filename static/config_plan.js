(() => {
    const $=id=>document.getElementById(id);
    const create=$("plan-create"),verify=$("plan-verify"),exportButton=$("plan-export"),result=$("plan-result");
    const register=$("plan-register"), simulate=$("plan-simulate"), simulationResult=$("simulation-result");
    let simulation=null, simulationMessage="";
    let plan=null,busy=false,message="";
    function node(tag,value){const n=document.createElement(tag);n.textContent=String(value??"");return n;}
    function render(){
        create.disabled=busy;verify.disabled=busy||!plan;
        exportButton.disabled=busy||!plan?.can_export;
        register.disabled=busy||!plan?.can_export;
        simulate.disabled=busy||!plan?.can_export;
        simulationResult.replaceChildren();
        if(simulationMessage)simulationResult.append(node("p",t(simulationMessage)));
        if(simulation){
            simulationResult.append(node("p",t("check_files")+": "+simulation.files),node("p",t("simulation_changes")+": "+simulation.changes));
            for(const s of simulation.scenarios)simulationResult.append(node("p",t("simulation_"+s.scenario)+": "+t(s.passed?"simulation_pass":"simulation_failed")));
            simulationResult.append(node("p",t("simulation_limit")));
        }
        result.replaceChildren();
        if(message)result.append(node("p",t(message)));
        if(!plan)return;
        const m=plan.manifest;
        result.append(node("p",t("model")+": "+(m.model||t("unknown"))),node("p",t("check_files")+": "+m.source_files.length));
        for(const c of m.changes){
            const box=document.createElement("section");
            box.append(node("h3",c.path),node("p",c.size_bytes+" B"),
                node("p",t("plan_before")+" SHA-256: "+c.before_sha256),
                node("p",t("plan_after")+" SHA-256: "+c.after_sha256));result.append(box);
        }
        for(const reason of plan.reasons)result.append(node("p",t(reason)));
        result.append(node("p",t("plan_token")+": "+plan.token));
    }
    async function run(action){
        if(busy)return;busy=true;message="loading";simulation=null;simulationMessage="";render();
        try{
            const r=await fetch("/api/configuration/plan",action==="create"?{cache:"no-store"}:{
                method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:JSON.stringify({action,token:plan.token})
            });
            if(r.status===401){location.replace("/login");return;}
            if(!r.ok){const d=await r.json();throw Error(d.error||"server_unavailable");}
            if(action==="export"){
                const url=URL.createObjectURL(await r.blob()),a=document.createElement("a");
                a.href=url;a.download="x4-config-plan.zip";document.body.append(a);a.click();a.remove();
                setTimeout(()=>URL.revokeObjectURL(url),30000);message="plan_exported";
            }else{plan=await r.json();message=plan.can_export?"plan_ready":"plan_blocked";}
        }catch(e){plan=null;message=e.message in translations?e.message:"server_unavailable";}
        finally{busy=false;render();}
    }
    create.onclick=()=>run("create");verify.onclick=()=>run("verify");
    exportButton.onclick=()=>{if(confirm(t("plan_export_question")))run("export");};
    register.onclick=async()=>{
        if(busy||!plan?.can_export)return;
        busy=true;message="loading";render();
        try{
            const r=await fetch("/api/configuration/history",{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:JSON.stringify({action:"register",token:plan.token})});
            if(r.status===401){location.replace("/login");return;}
            const d=await r.json();if(!r.ok)throw Error(d.error||"server_unavailable");
            message="history_registered";document.dispatchEvent(new Event("configHistoryChanged"));
        }catch(e){message=e.message in translations?e.message:"server_unavailable";}
        finally{busy=false;render();}
    };
    simulate.onclick=async()=>{
        if(busy||!plan?.can_export)return;
        busy=true;simulation=null;simulationMessage="loading";render();
        try{
            const r=await fetch("/api/configuration/simulate",{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:JSON.stringify({token:plan.token})});
            if(r.status===401){location.replace("/login");return;}
            const data=await r.json();if(!r.ok)throw Error(data.error||"simulation_failed");
            simulation=data;simulationMessage=data.passed?"simulation_pass":"simulation_failed";
        }catch(e){simulationMessage=e.message in translations?e.message:"simulation_failed";}
        finally{busy=false;render();}
    };
    document.addEventListener("languageChanged",render);
})();
