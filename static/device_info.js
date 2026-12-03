(() => {
    const $=id=>document.getElementById(id);
    const kind=$("device-page").dataset.page;
    let data=null,busy=false,error="";
    function node(tag,value){const n=document.createElement(tag);n.textContent=String(value??"—");return n;}
    function row(box,key,value){
        const div=document.createElement("div");div.className="data-row";
        div.append(node("span",t(key)),node("span",value??"—"));box.append(div);
    }
    function section(name){const box=document.createElement("section");box.append(node("h2",name));$("device-result").append(box);return box;}
    function render(){
        $("device-refresh").disabled=busy;
        $("device-status").textContent=t(error||(busy?"loading":"read_only"));
        $("device-result").replaceChildren();if(!data)return;
        if(kind==="firmware"){
            const head=section("Klipper");row(head,"version",data.klipper_version);row(head,"status",t(data.state));
            const controllers=section(t("connected_mcu"));
            if(!data.controllers.length)controllers.append(node("p",t("not_detected")));
            for(const mcu of data.controllers){
                controllers.append(node("h3",mcu.name));row(controllers,"version",mcu.version);
                row(controllers,"controller",mcu.type);row(controllers,"clock",mcu.clock);row(controllers,"build_info",mcu.build);
            }
            const usb=section(t("usb_devices"));
            for(const dev of data.devices){
                row(usb,"device",dev.by_id);row(usb,"model",dev.product);row(usb,"USB VID:PID",dev.vid+":"+dev.pid);
            }
        }else{
            const services=section(t("services"));
            for(const item of data.services){row(services,item.name,item.ActiveState?item.ActiveState+" / "+item.LoadState:"—");}
            const connectors=section(t("display_connectors"));
            for(const item of data.connectors){row(connectors,item.name,item.status);row(connectors,"display_modes",item.modes);}
            if(!data.connectors.length)connectors.append(node("p",t("not_detected")));
            const fb=section("Framebuffer");
            for(const item of data.framebuffers){row(fb,item.name,item.driver);row(fb,"display_modes",item.size);}
            if(!data.framebuffers.length)fb.append(node("p",t("not_detected")));
        }
    }
    async function refresh(){
        if(busy)return;busy=true;error="";data=null;render();
        try{
            const r=await fetch("/api/device/"+kind,{cache:"no-store"});
            if(r.status===401){location.replace("/login");return;}
            if(!r.ok)throw Error("server_unavailable");data=await r.json();
        }catch{error="server_unavailable";}
        finally{busy=false;render();}
    }
    $("device-refresh").onclick=refresh;document.addEventListener("languageChanged",render);
    initLanguage().then(refresh).catch(()=>{error="server_unavailable";render();});
})();
