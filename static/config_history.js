(() => {
    const $=id=>document.getElementById(id);
    const list=$("history-list"), refresh=$("history-refresh");
    let items=[],busy=false,message="";
    function node(tag,value){const n=document.createElement(tag);n.textContent=String(value??"");return n;}
    function render(){
        refresh.disabled=busy;$("history-status").textContent=message?t(message):"";
        list.replaceChildren();
        if(!items.length)list.append(node("p",t("no_items")));
        for(const item of items){
            const card=document.createElement("section");
            card.append(node("h3",item.damaged?t("history_invalid"):item.model+" · "+item.created_at));
            if(!item.damaged){
                card.append(node("p",t("check_files")+": "+item.count),node("p",t("plan_token")+": "+item.token));
                const o=item.observation;
                if(o){
                    card.append(node("p",t(o.outcome)),node("p",t("preflight_checked")+" "+o.checked_at),node("p","Klipper: "+t(o.klipper_state)),node("p",t("history_not_loaded")));
                    const details=document.createElement("details");details.append(node("summary",t("check_files")));
                    for(const file of o.files)details.append(node("p",file.path+" — "+t(file.state)));
                    card.append(details);
                }else card.append(node("p",t("history_not_checked")));
            }
            for(const action of ["observe","delete"]){
                const b=node("button",t(action==="observe"?"history_observe":"history_delete"));b.className="action-button";b.type="button";b.disabled=busy||(action==="observe"&&item.damaged);
                b.onclick=()=>{if(action==="delete"&&!confirm(t("history_delete_question")))return;run(action,item.id);};card.append(b);
            }
            list.append(card);
        }
    }
    async function api(data){
        const r=await fetch("/api/configuration/history",data?{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:JSON.stringify(data)}:{cache:"no-store"});
        if(r.status===401){location.replace("/login");throw Error("forbidden");}
        const d=await r.json();if(!r.ok)throw Error(d.error||"server_unavailable");return d;
    }
    async function run(action,id){
        if(busy)return;busy=true;message="loading";render();
        try{
            if(action)await api({action,id,confirm:action==="delete"});
            items=(await api()).items;message="";
        }catch(e){message=e.message in translations?e.message:"server_unavailable";}
        finally{busy=false;render();}
    }
    refresh.onclick=()=>run();
    document.addEventListener("configHistoryChanged",()=>run());
    document.addEventListener("languageChanged",render);
    // Shared configuration.js initializes language; load on explicit refresh.
})();
