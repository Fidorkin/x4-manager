(() => {
    const $ = id => document.getElementById(id);
    const lang = () => document.documentElement.lang === "en" ? "en" : "ru";
    const text = {
        ru: {loading:"Загрузка...", noData:"Нет данных с eMMC", ready:"Данные eMMC обновлены",
            used:"Занято", free:"Свободно", total:"Размер раздела", device:"Устройство", refresh:"Обновить"},
        en: {loading:"Loading...", noData:"No eMMC data", ready:"eMMC data updated",
            used:"Used", free:"Free", total:"Partition size", device:"Device", refresh:"Refresh"}
    };
    const number = value => new Intl.NumberFormat(lang(), {minimumFractionDigits:2, maximumFractionDigits:2}).format(value);
    const gib = value => number(value / (1024 ** 3)) + " GB";
    const btn=$("emmc-refresh");
    function unavailable(){
        $("emmc-status").textContent=text[lang()].noData;
        $("emmc-percent").textContent=lang()==="ru"?"##,##%":"##.##%";
        $("emmc-free").textContent="## "+(lang()==="ru"?"ГБ":"GB");
        $("emmc-used").textContent="## "+(lang()==="ru"?"ГБ":"GB");
        $("emmc-total").textContent="## "+(lang()==="ru"?"ГБ":"GB");
        $("emmc-device").textContent="##";
        $("emmc-bar").removeAttribute("value");
    }
    function render(data){
        if(!data || data.available!==true || !Number.isFinite(data.percent) ||
           !Number.isFinite(data.total_bytes) || !Number.isFinite(data.used_bytes) ||
           !Number.isFinite(data.free_bytes)){unavailable();return;}
        $("emmc-status").textContent=text[lang()].ready;
        $("emmc-percent").textContent=number(data.percent)+"%";
        $("emmc-free").textContent=gib(data.free_bytes);
        $("emmc-used").textContent=gib(data.used_bytes);
        $("emmc-total").textContent=gib(data.total_bytes);
        $("emmc-device").textContent=data.device||"##";
        $("emmc-bar").value=Math.max(0,Math.min(100,data.percent));
    }
    async function refresh(){
        btn.disabled=true;
        try{
            const response=await fetch("/api/equipment/emmc",{cache:"no-store"});
            const data=await response.json();
            if(!response.ok)throw Error();
            render(data);
        }catch{unavailable();}
        finally{btn.disabled=false;}
    }
    async function syncComponents(inventory){
        try{
            const data=inventory||await (await fetch("/api/components",{cache:"no-store"})).json();
            const items=Array.isArray(data.items)?data.items:[];
            const module=items.find(item=>item.id==="equipment"&&item.kind==="module");
            const enabled=Boolean(module&&module.enabled&&!module.damaged);
            $("equipment-workspace").hidden=!enabled;
            const state=$("equipment-module-state");
            state.hidden=enabled;
            if(!enabled)state.textContent=lang()==="ru"?"Модуль «Оборудование» не установлен или отключён. Управление доступно в настройках менеджера.":"The Equipment module is not installed or is disabled. Manage it in Manager settings.";
            const extension=items.find(item=>item.id==="equipment.emmc"&&item.kind==="extension");
            $("equipment-emmc-extension").hidden=!(enabled&&extension&&extension.enabled&&!extension.damaged);
        }catch(error){console.warn("Could not read Equipment component state",error);}
    }
    async function showHistory(componentId){
        const dialog=$("component-history-dialog"),title=$("component-history-title"),body=$("component-history-body");
        if(!dialog||!title||!body)return;
        const language=lang(),messages={
            ru:{title:"История версий",offline:"Для просмотра истории включите ONLINE в правой шапке.",missing:"В API пока нет истории этого компонента.",failed:"Не удалось загрузить историю версий. Проверьте подключение к API."},
            en:{title:"Version history",offline:"Turn ONLINE on in the right header to view history.",missing:"No release history for this component is available in the API yet.",failed:"Could not load version history. Check the API connection."}
        }[language];
        title.textContent=messages.title+" · "+componentId;body.replaceChildren();
        try{
            const settingsResponse=await fetch("/api/settings",{cache:"no-store"});
            const settings=await settingsResponse.json();
            if(settings.online!==true){body.append(document.createTextNode(messages.offline));dialog.showModal();return;}
            const response=await fetch("/api/online/components",{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:"{}",cache:"no-store"});
            if(!response.ok)throw Error();
            const data=await response.json(),item=(data.items||[]).find(entry=>entry.id===componentId);
            if(!item){body.append(document.createTextNode(messages.missing));dialog.showModal();return;}
            for(const release of item.history||[]){
                const entry=document.createElement("section"),heading=document.createElement("h3");
                heading.textContent="v"+release.version;entry.append(heading);
                const notes=release.notes?.[language]||release.notes?.en||"";
                if(notes){const p=document.createElement("p");p.textContent=notes;entry.append(p);}
                body.append(entry);
            }
        }catch{body.append(document.createTextNode(messages.failed));}
        dialog.showModal();
    }
    $("equipment-module-version")?.addEventListener("click",()=>showHistory("equipment"));
    $("emmc-version")?.addEventListener("click",()=>showHistory("equipment.emmc"));
    function localize(){
        const t=text[lang()];
        $("emmc-label-used").textContent=t.used;
        $("emmc-label-used-size").textContent=t.used;
        $("emmc-label-free").textContent=t.free;
        $("emmc-label-total").textContent=t.total;
        $("emmc-label-device").textContent=t.device;
        btn.textContent=t.refresh;
    }
    btn.addEventListener("click",refresh);
    document.addEventListener("languageChanged",()=>{localize();refresh();syncComponents();});
    document.addEventListener("x4-components-changed",event=>syncComponents(event.detail));
    localize();syncComponents();refresh();setInterval(refresh,60000);
})();
