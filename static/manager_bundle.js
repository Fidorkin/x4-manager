(() => {
    const result=document.getElementById("manager-update-result");
    let busy=false,data=null,message="";
    function node(tag,value){const n=document.createElement(tag);n.textContent=String(value);return n;}
    function render(){
        result.replaceChildren();
        if(message)result.append(node("p",t(message)));
        if(!data)return;
        result.append(node("p",t("plan_before")+": "+data.current_version),
            node("p",t("plan_after")+": "+data.version),node("p","Git: "+data.commit),
            node("p",t("check_files")+": "+data.files.length),node("p",t("manager_validation_note")));
        const details=document.createElement("details");details.append(node("summary",t("check_files")));
        for(const name of data.files)details.append(node("p",name));
        result.append(details);
    }
    window.inspectManagerBundle=async key=>{
        if(busy)return;busy=true;data=null;message="loading";render();
        try{
            const r=await fetch("/api/packages/manager",{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:JSON.stringify({key})});
            if(r.status===401){location.replace("/login");return;}
            const d=await r.json();if(!r.ok)throw Error(d.error||"server_unavailable");
            data=d;message="manager_inspected";
        }catch(e){message=e.message in translations?e.message:"server_unavailable";}
        finally{busy=false;render();}
    };
    document.addEventListener("languageChanged",render);
})();
