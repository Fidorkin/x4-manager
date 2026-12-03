(() => {
    const current=document.getElementById("check-current"), drafts=document.getElementById("check-drafts");
    const result=document.getElementById("check-result");
    let data=null, error="", busy=false;
    function node(tag,value){const n=document.createElement(tag);n.textContent=String(value??"");return n;}
    function render(){
        current.disabled=drafts.disabled=busy;
        result.replaceChildren();
        if(busy){result.append(node("p",t("loading")));return;}
        if(error){result.append(node("p",t(error)));return;}
        if(!data)return;
        result.append(node("h3",t(data.passed?"check_passed":"check_failed")),
            node("p",t(data.use_drafts?"check_drafts":"check_current")),
            node("p",t("check_files")+": "+data.files.length+" · "+t("check_sections")+": "+data.sections+" · "+t("cfg_macros")+": "+data.macros));
        for(const issue of data.issues){
            const p=node("p",issue.path+(issue.line?":"+issue.line:"")+" — "+t(issue.code)+(issue.detail?" ("+issue.detail+")":""));
            p.className=issue.level==="error"?"error":"inactive";result.append(p);
        }
        result.append(node("p",t("check_explanation")));
    }
    async function run(mode){
        if(busy)return;busy=true;data=null;error="";render();
        try{
            const r=await fetch("/api/configuration/check?mode="+mode,{cache:"no-store"});
            if(r.status===401){location.replace("/login");return;}
            const payload=await r.json();if(!r.ok)throw Error(payload.error||"server_unavailable");
            data=payload;
        }catch(e){error=e.message in translations?e.message:"server_unavailable";}
        finally{busy=false;render();}
    }
    current.onclick=()=>run("current");drafts.onclick=()=>run("drafts");
    document.addEventListener("languageChanged",render);
})();
