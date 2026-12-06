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
    document.addEventListener("languageChanged",()=>{localize();refresh();});
    localize();refresh();setInterval(refresh,60000);
})();
