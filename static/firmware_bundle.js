(() => {
    const $=id=>document.getElementById(id);
    const select=$("fw-package");if(!select)return;
    const result=$("fw-result"), refresh=$("fw-refresh"), inspect=$("fw-inspect");
    let report=null, busy=false, message="";
    function node(tag,value){const n=document.createElement(tag);n.textContent=String(value??"");return n;}
    function render(){
        refresh.disabled=select.disabled=busy;inspect.disabled=busy||!select.value;
        $("fw-status").textContent=message?t(message):"";
        result.replaceChildren();if(!report)return;
        const m=report.manifest;
        result.append(node("p",t("version")+": "+m.version),
            node("p",t("fw_current")+": "+(report.current_mcu_version||t("unknown"))),
            node("p","SHA-256: "+m.image_sha256),
            node("p",t("fw_expected")+" / "+t("fw_observed")));
        for(const c of report.checks){
            const row=document.createElement("div");row.className="data-row";
            row.append(node("span",t(c.key)),node("span",t(c.expected)+" / "+(c.actual?t(c.actual):t("unknown"))+" — "+t(c.state)));
            row.lastChild.className=c.state==="fw_match"?"ok":c.state==="fw_mismatch"?"error":"inactive";
            result.append(row);
        }
        result.append(node("p",t("fw_no_authorization")));
    }
    async function run(action){
        if(busy)return;busy=true;message="loading";report=null;render();
        try{
            const r=await fetch(action==="refresh"?"/api/packages":"/api/device/firmware/inspect",
                action==="refresh"?{cache:"no-store"}:{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:JSON.stringify({key:select.value})});
            if(r.status===401){location.replace("/login");return;}
            const data=await r.json();if(!r.ok)throw Error(data.error||"server_unavailable");
            if(action==="refresh"){
                select.replaceChildren();
                const empty=node("option","—");empty.value="";select.append(empty);
                for(const item of data.items){
                    if(!item.size_ok||item.package?.category!=="firmware"||!item.package.name.toLowerCase().endsWith(".zip"))continue;
                    const option=node("option",item.package.name+" · "+item.model);option.value=item.key;select.append(option);
                }
                message=select.options.length>1?"package_ready":"no_items";
            }else{report=data;message=data.metadata_match?"fw_metadata_match":"fw_metadata_incomplete";}
        }catch(e){message=e.message in translations?e.message:"server_unavailable";}
        finally{busy=false;render();}
    }
    refresh.onclick=()=>run("refresh");inspect.onclick=()=>run("inspect");
    select.onchange=()=>{report=null;message="";render();};
    document.addEventListener("languageChanged",render);
    // Shared device_info.js handles initialization. No extra polling.
})();
