let currentLanguage = "ru";
let translations = {};
const extraLanguages = ["lv","lt","et","de","fr","es","pl","uk"];
let installedLanguages = [];

try {
    const saved = localStorage.getItem("asm_language");

    if (["ru", "en", ...extraLanguages].includes(saved)) {
        currentLanguage = saved;
    }
} catch (error) {
    console.warn(error);
}

function t(key) {
    return translations[key] ?? key;
}

async function setLanguage(language) {
    if (!["ru", "en", ...installedLanguages].includes(language)) {
        language = "ru";
    }

    const response = await fetch(
        extraLanguages.includes(language) ? `/api/languages/${language}` : `/static/locales/${language}.json`,
        { cache: "no-store" }
    );

    if (!response.ok) {
        throw new Error("Translation loading failed");
    }

    const data = await response.json();
    translations = extraLanguages.includes(language) ? data.translations : data;
    const selector = document.getElementById("extra-language");
    if (selector) selector.value = extraLanguages.includes(language) ? language : "";
    currentLanguage = language;

    try {
        localStorage.setItem("asm_language", language);
    } catch (error) {
        console.warn(error);
    }

    document.documentElement.lang = language;

    document.querySelectorAll("[data-i18n]").forEach(node => {
        node.textContent = t(node.dataset.i18n);
    });

    document.querySelectorAll("[data-lang]").forEach(button => {
        const active = button.dataset.lang === language;

        button.classList.toggle("lang-active", active);
        button.setAttribute("aria-pressed", String(active));
    });

    document.dispatchEvent(new Event("languageChanged"));
}

async function initLanguage() {
    document.querySelectorAll("[data-lang]").forEach(button => {
        button.addEventListener("click", async () => {
            try {
                await setLanguage(button.dataset.lang);
            } catch (error) {
                console.error(error);
            }
        });
    });

    await refreshInstalledLanguages();
    try { await setLanguage(currentLanguage); }
    catch (error) { if (!extraLanguages.includes(currentLanguage)) throw error; await setLanguage("ru"); }
}

const mobileMenu = document.getElementById("mobile-menu");
if (mobileMenu) mobileMenu.addEventListener("change", () => { if (mobileMenu.value) location.assign(mobileMenu.value); });


// Visual preference only; never contacts Manager or changes printer settings.
(() => {
    const button=document.getElementById("theme-switch");
    let theme="dark";
    try {if(localStorage.getItem("x4_theme")==="light")theme="light";} catch {}
    function renderTheme(){
        document.documentElement.dataset.theme=theme;
        if(!button)return;
        const key=theme==="dark"?"theme_light":"theme_dark";
        button.dataset.i18n=key;
        button.textContent=t(key);
        button.setAttribute("aria-pressed",String(theme==="light"));
    }
    if(button)button.addEventListener("click",()=>{
        theme=theme==="dark"?"light":"dark";
        try{localStorage.setItem("x4_theme",theme);}catch{}
        renderTheme();
    });
    document.addEventListener("languageChanged",renderTheme);
    renderTheme();
})();

/* Collapsible navigation rail and mobile overlay. Browser preference only. */
(() => {
    const paths={
        home:"M3 10 12 3l9 7v11h-6v-7H9v7H3z",settings:"M4 7h16M4 17h16M8 4v6M16 14v6",hardware:"M6 6h12v12H6zM9 9h6v6H9zM3 9h3M3 15h3M18 9h3M18 15h3M9 3v3M15 3v3M9 18v3M15 18v3",firmware:"M12 3 5 13h6l-1 8 9-12h-7z",display:"M3 4h18v13H3zM8 21h8M12 17v4",config:"M6 3h8l4 4v14H6zM14 3v5h4M9 12h6M9 16h6",updates:"M20 7v5h-5M4 17v-5h5M5 8a8 8 0 0 1 13-3l2 3M4 16l2 3a8 8 0 0 0 13-3",packages:"M3 7l9-4 9 4v10l-9 4-9-4zM3 7l9 5 9-5M12 12v9",maintenance:"m14 6 4-4 4 4-4 4-3-1-8 12-4-4 12-8z",diagnostics:"M3 12h4l3-7 4 14 3-7h4",shops:"M3 4h2l3 11h10l3-8H6M9 21h.1M18 21h.1",announcements:"M3 9h4l12-5v16L7 15H3zM7 15l2 6h3l-2-5",help:"M4 4h7v16H4zM13 4h7v16h-7z",power:"M12 3v9M6 5a9 9 0 1 0 12 0",printers:"M6 8V3h12v5M6 17H3V8h18v9h-3M6 14h12v7H6z",emmc:"M4 5h16v14H4zM7 9h10M7 13h10",stats:"M4 20V4M4 20h17M8 16v-4M13 16V6M18 16V9",errors:"M12 3 2 21h20zM12 9v5M12 17v.1",activity:"M4 4h16v16H4zM8 8h8M8 12h8M8 16h5",menu:"M4 6h16M4 12h16M4 18h16",close:"M6 6l12 12M18 6 6 18"};
    function icon(name){
        const ns="http://www.w3.org/2000/svg",s=document.createElementNS(ns,"svg"),p=document.createElementNS(ns,"path");
        s.setAttribute("viewBox","0 0 24 24");s.setAttribute("class","nav-icon");s.setAttribute("aria-hidden","true");s.setAttribute("fill","none");s.setAttribute("stroke","currentColor");s.setAttribute("stroke-width","1.7");s.setAttribute("stroke-linecap","round");s.setAttribute("stroke-linejoin","round");p.setAttribute("d",paths[name]||paths.config);s.append(p);return s;
    }
    function mount({drawer,nav,toggle,main,backdrop,key,icons,selected}){
        if(!drawer||!nav||!toggle||!main||!backdrop)return null;
        const mq=matchMedia("(max-width:760px)");
        let collapsed=false,opened=false;
        try{collapsed=localStorage.getItem(key)==="collapsed";}catch{}
        document.body.classList.add("nav-enhanced");
        function label(ru,en){return document.documentElement.lang==="ru"?ru:en;}
        function decorate(){
            [...nav.children].forEach((item,i)=>{
                if(!item.matches("a,button"))return;
                let span=item.querySelector(".nav-label");
                if(!span){
                    span=document.createElement("span");span.className="nav-label";span.textContent=item.textContent;
                    if(item.dataset.i18n){span.dataset.i18n=item.dataset.i18n;delete item.dataset.i18n;}
                    item.replaceChildren(icon(icons[i]),span);
                }
                item.title=span.textContent;item.setAttribute("aria-label",span.textContent);
            });
        }
        function render(){
            const mobile=mq.matches;
            const dock=document.getElementById("nav-toggle-dock");
            const compact=document.querySelector(".nav-compact-bar");
            if(mobile&&compact)compact.prepend(toggle);
            else if(dock)dock.prepend(toggle);
            document.body.classList.toggle("nav-collapsed",!mobile&&collapsed);
            document.body.classList.toggle("nav-open",mobile&&opened);
            drawer.inert=mobile&&!opened;
            main.inert=mobile&&opened;
            backdrop.hidden=!(mobile&&opened);
            toggle.replaceChildren(icon(mobile&&opened?"close":"menu"));
            const text=mobile?(opened?label("Закрыть меню","Close menu"):label("Открыть меню","Open menu")):(collapsed?label("Развернуть меню","Expand menu"):label("Свернуть меню","Collapse menu"));
            toggle.title=text;toggle.setAttribute("aria-label",text);toggle.setAttribute("aria-expanded",String(mobile?opened:!collapsed));
            const current=selected();const title=document.getElementById("nav-current");
            if(title)title.textContent=current||"";
        }
        function close(focus=true){if(!opened)return;opened=false;render();if(focus)toggle.focus();}
        toggle.addEventListener("click",()=>{
            if(mq.matches){opened=!opened;render();if(opened)(nav.querySelector('[aria-current="page"]')||nav.querySelector("a,button"))?.focus();else toggle.focus();}
            else{collapsed=!collapsed;try{localStorage.setItem(key,collapsed?"collapsed":"expanded");}catch{}render();}
        });
        backdrop.addEventListener("click",()=>close());
        nav.addEventListener("click",e=>{const target=e.target.closest("a,button");if(target&&!target.classList.contains("disabled")&&!target.disabled)close(false);});
        document.addEventListener("keydown",e=>{if(e.key==="Escape"&&opened){e.preventDefault();close();}});
        mq.addEventListener("change",()=>{opened=false;render();});
        const refresh=()=>{decorate();render();};
        refresh();
        return {refresh,close};
    }
    window.X4Navigation={mount,icon};
})();

(() => {
    const drawer=document.getElementById("x4-drawer"),main=document.querySelector("main");
    if(!drawer||!main)return;
    const shell=document.createElement("div");shell.className="nav-shell";drawer.before(shell);shell.append(drawer,main);
    const nav=drawer.querySelector("nav");
    const controller=window.X4Navigation.mount({drawer,nav,main,toggle:document.getElementById("nav-toggle"),backdrop:document.getElementById("nav-backdrop"),key:"x4_manager_nav",icons:["home","settings","hardware","firmware","display","config","updates","packages","maintenance","diagnostics","shops","announcements","help","activity","power"],selected:()=>nav.querySelector('[aria-current="page"] .nav-label')?.textContent||""});
    document.addEventListener("languageChanged",()=>controller?.refresh());
    async function applyComponents(items){
        try{
            const inventory=items||await (await fetch("/api/components",{cache:"no-store"})).json();
            const modules=new Map((inventory.items||[]).filter(item=>item.kind==="module").map(item=>[item.id,item]));
            nav.querySelectorAll("[data-component-id]").forEach(link=>{
                const module=modules.get(link.dataset.componentId);
                link.hidden=!(module&&module.enabled&&!module.damaged);
            });
        }catch(error){console.warn("Could not read installed module state",error);}
    }
    applyComponents();
    document.addEventListener("x4-components-changed",event=>applyComponents(event.detail));
})();


// The global network mode is the server's saved setting, not a ping result.
// Public preview never reads or writes real settings.
(() => {
    const button=document.getElementById("mode-switch"),notice=document.getElementById("mode-notice");
    if(!button)return;
    const demo=Boolean(document.body.dataset.demoPage);
    let state=null,busy=false,message="";
    function render(){
        const mode=state?.online===true?"online":state?.online===false?"offline":"unknown";
        button.dataset.mode=mode;
        button.textContent=mode==="unknown"?t(demo?"demo_no_data":"unknown"):mode.toUpperCase();
        button.disabled=demo||busy||!state;
        button.title=t(demo?"mode_demo":mode==="online"?"mode_online_hint":mode==="offline"?"mode_offline_hint":"mode_unknown");
        button.setAttribute("aria-label",button.title);
        button.setAttribute("aria-pressed",String(mode==="online"));
        notice.textContent=message?t(message):"";
    }
    function accept(value,notify=true){
        if(!value||typeof value.online!=="boolean"||!["","x4-pro","x4-plus"].includes(value.model))throw Error("server_unavailable");
        state=value;
        if(notify)document.dispatchEvent(new CustomEvent("x4-settings-changed",{detail:state}));
    }
    async function request(data,path="/api/settings"){
        const r=await fetch(path,data?{method:"POST",headers:{"Content-Type":"application/json","X-X4-Request":"local"},body:JSON.stringify(data)}:{cache:"no-store"});
        if(r.status===401){location.replace("/login");throw Error("forbidden");}
        const d=await r.json();if(!r.ok)throw Error(d.error||"server_unavailable");return d;
    }
    async function refresh(){
        if(demo||busy)return;
        busy=true;render();
        try{accept(await request());message="";}
        catch{state=null;message="mode_unknown";}
        finally{busy=false;render();}
    }
    const dialog=document.getElementById("mode-dialog"),checkbox=document.getElementById("mode-statistics");
    async function chooseStatistics(){
        const previous=await request(null,"/api/feedback");
        if(typeof previous.enabled!=="boolean")throw Error("feedback_state_invalid");
        checkbox.checked=previous.enabled;
        dialog.returnValue="";
        const decision=new Promise(resolve=>dialog.addEventListener("close",()=>resolve(dialog.returnValue==="online"?checkbox.checked:null),{once:true}));
        dialog.showModal();
        return {enabled:await decision,expected_enabled:previous.enabled};
    }
    button.onclick=async()=>{
        if(demo||busy||!state)return;
        const expected=state.online,online=!expected;
        if(!online&&!confirm(t("mode_confirm_offline")))return;
        busy=true;message="";render();
        try{
            if(online){
                const selection=await chooseStatistics();
                if(selection.enabled===null)return;
                const result=await request({action:"online_mode",confirm:true,expected_online:false,
                    ...selection,consent:selection.enabled},"/api/feedback");
                accept({online:result.online,model:result.model});
                document.dispatchEvent(new CustomEvent("x4-feedback-changed",{detail:result.feedback}));
            }else accept(await request({action:"mode",online:false,expected,confirm:true}));
            message="mode_saved";
        }catch(e){
            const failure=e.message in translations?e.message:"settings_write_failed";
            try{accept(await request());}catch{state=null;}
            try{
                const feedback=await request(null,"/api/feedback");
                document.dispatchEvent(new CustomEvent("x4-feedback-changed",{detail:feedback}));
            }catch{}
            message=failure;
        }
        finally{busy=false;render();}
    };
    document.addEventListener("x4-settings-changed",e=>{try{accept(e.detail,false);render();}catch{}});
    document.addEventListener("languageChanged",render);
    window.addEventListener("focus",refresh);
    render();refresh();
})();

async function refreshInstalledLanguages() {
    const selector = document.getElementById("extra-language");
    if (!selector || document.body.hasAttribute("data-demo-page")) return;
    try {
        const response = await fetch("/api/languages", {cache:"no-store"});
        if (!response.ok) return;
        const data = await response.json();
        installedLanguages = extraLanguages.filter(code => data.items.some(item => item.language === code));
        selector.replaceChildren(new Option("＋", ""));
        for (const code of installedLanguages) selector.add(new Option(code.toUpperCase(),code));
        selector.hidden = !installedLanguages.length;
        selector.value = installedLanguages.includes(currentLanguage) ? currentLanguage : "";
    } catch {}
}
document.getElementById("extra-language")?.addEventListener("change", async event => {
    if (!event.target.value) return;
    try { await setLanguage(event.target.value); }
    catch { await setLanguage("ru"); }
});


/* The API version is shown only after a successful health check in ONLINE mode. */
(() => {
    const apiVersion=document.getElementById("api-version-value");
    const coreLabel=document.getElementById("core-version-label");
    if(!apiVersion)return;
    let checking=false;
    function localizeVersionLabels(){
        if(coreLabel)coreLabel.textContent=document.documentElement.lang==="en"?"Core":"Ядро";
        const apiLabel=document.getElementById("api-version-label");
        if(apiLabel)apiLabel.textContent="API";
    }
    async function refreshApiVersion(){
        if(checking)return;
        checking=true;
        apiVersion.textContent="—";
        try{
            const settingsResponse=await fetch("/api/settings",{cache:"no-store"});
            if(!settingsResponse.ok)return;
            const settings=await settingsResponse.json();
            if(settings.online!==true)return;
            const response=await fetch("/api/online/health",{
                method:"POST",
                headers:{"Content-Type":"application/json","X-X4-Request":"local"},
                body:"{}",
                cache:"no-store"
            });
            if(!response.ok)return;
            const data=await response.json();
            if(settings.online===true&&typeof data.version==="string")apiVersion.textContent=data.version;
        }catch(error){console.warn("Could not read X4 API version",error);}
        finally{checking=false;}
    }
    document.addEventListener("languageChanged",localizeVersionLabels);
    document.addEventListener("x4-settings-changed",refreshApiVersion);
    localizeVersionLabels();
    refreshApiVersion();
})();
