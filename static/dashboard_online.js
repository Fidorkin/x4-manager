(() => {
    const $=id=>document.getElementById(id);
    async function check(kind,button,result){
        button.disabled=true;result.textContent=t("loading");
        try{
            const response=await fetch("/api/online/"+kind,{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:"{}"});
            const data=await response.json();
            if(!response.ok)throw Error(data.error||"server_unavailable");
            result.replaceChildren();
            if(kind==="updates"&&!data.enabled){result.textContent=t("updates_disabled");return;}
            if(!Array.isArray(data.items)||!data.items.length){result.textContent=t("no_items");return;}
            for(const item of data.items.slice(0,3)){
                const p=document.createElement("p");
                p.textContent=String(kind==="updates"?item.version:item.title||"").slice(0,200);
                result.append(p);
            }
        }catch(e){result.textContent=t(Object.hasOwn(translations,e.message)?e.message:"server_unavailable");}
        finally{button.disabled=false;}
    }
    for(const [kind,id,output] of [["updates","dashboard-check-updates","dashboard-update-result"],["announcements","dashboard-check-news","dashboard-news-result"]]){
        const b=$(id),r=$(output);if(b&&r)b.addEventListener("click",()=>check(kind,b,r));
    }
})();
