(() => {
    const $ = id => document.getElementById(id);
    const page = $("online-page").dataset.page;
    const kind = page === "settings" ? "health" : page;
    const result = $("online-result"), refresh = $("online-refresh"), next = $("online-next");
    const componentsRead=$("components-read"),componentsStatus=$("components-status"),componentsResult=$("components-result");
    let settings = null, cursor = null, busy = false, message = "loading";
    const publishSettings=()=>document.dispatchEvent(new CustomEvent("x4-settings-changed",{detail:settings}));
    function node(tag, value) { const n = document.createElement(tag); n.textContent = String(value ?? ""); return n; }
    function status(key) { message = key; $("online-state").textContent = t(key); }
    function sync() {
        refresh.disabled = busy || !settings?.online || (kind !== "health" && !settings?.model);
        next.disabled = refresh.disabled;
        result.querySelectorAll("button[data-stage]").forEach(b=>b.disabled=busy || !settings?.online || b.dataset.blocked==="true");
        if ($("save-settings")) $("save-settings").disabled = busy || !settings;
        if(componentsRead)componentsRead.disabled=busy;
    }
    function stateLabel() {
        return !settings ? "server_unavailable" : !settings.online ? "offline" : !settings.model && kind !== "health" ? "select_model" : "online_ready";
    }
    async function local(path, data) {
        const response = await fetch(path, data === undefined ? {cache:"no-store"} : {
            method:"POST", headers:{"Content-Type":"application/json","X-X4-Request":"local"}, body:JSON.stringify(data)
        });
        if (response.status === 401) { location.replace("/login"); throw Error("forbidden"); }
        const payload = await response.json();
        if (!response.ok) throw Error(payload.error || "server_unavailable");
        return payload;
    }
    function showItems(data) {
        if (kind === "health") {
            result.append(node("p", "X4 API: " + (data.version || "—")));
            result.append(node("p", t("status") + ": " + String(data.status || "—")));
            return;
        }
        if (kind === "updates" && !data.enabled) { result.append(node("p", t("updates_disabled"))); return; }
        if (!data.items.length) { result.append(node("p", t("no_items"))); return; }
        for (const item of data.items) {
            const box = document.createElement("section");
            if (kind === "updates") {
                box.append(node("h2", item.version), node("p", item.notes), node("p", t("metadata_only")));
                for (const pkg of item.packages) {
                    const row=document.createElement("div");row.className="package-row";
                    row.append(node("p",pkg.name+" · "+pkg.version+" · "+pkg.size_bytes+" B"),node("p","SHA-256: "+pkg.sha256));
                    if(pkg.version_comparison&&pkg.version_comparison!=="version_unknown")row.append(node("p",t(pkg.version_comparison)));
                    const b=node("button",t("package_stage"));b.type="button";b.className="action-button";b.dataset.stage="true";
                    const blocked=pkg.category==="emmc"||pkg.size_bytes>8*1024*1024;
                    b.dataset.blocked=String(blocked);b.disabled=blocked||busy;
                    b.onclick=async()=>{
                        if(busy||blocked||!confirm(t("package_stage_question")))return;
                        busy=true;sync();status("loading");
                        try{
                            const downloadConsent=confirm(t("download_report_consent"));
                            const data=await local("/api/packages",{action:"stage",release:item.id,package_id:pkg.id,model:pkg.model,sha256:pkg.sha256,download_consent:downloadConsent});
                            status(data.verified?"package_verified":"package_ready");
                        }catch(e){status(e.message in translations?e.message:"server_unavailable");}
                        finally{busy=false;sync();}
                    };
                    row.append(b);if(blocked)row.append(node("p",t("package_too_large")));box.append(row);
                }
            } else {
                box.append(node("h2", item.title), node("p", item.description ?? item.body));
                if (kind === "shops") {
                    try {
                        const u = new URL(item.url);
                        if (u.protocol === "https:" && !u.username && !u.password) {
                            const a = node("a", u.hostname);
                            a.href = u.href; a.target = "_blank"; a.rel = "noopener noreferrer"; box.append(a);
                        }
                    } catch {}
                }
            }
            result.append(box);
        }
    }
    function componentText(ru,en){return document.documentElement.lang==="en"?en:ru;}
    function showLocalComponents(items){
        const host=$("components-local-result");if(!host)return;host.replaceChildren();
        const localItems=(items||[]).filter(x=>!x.damaged);
        if(!localItems.length){host.append(node("p",componentText("Установленных компонентов пока нет.","No components installed yet.")));return;}
        for(const item of localItems){
            const box=document.createElement("section");
            box.append(node("h3",(item.name?.[document.documentElement.lang==="en"?"en":"ru"]||item.id)+" · v"+item.version));
            box.append(node("p",t(item.kind==="module"?"component_kind_module":"component_kind_extension")+" · "+item.id));
            if(item.module_id)box.append(node("p",t("component_parent")+": "+item.module_id));
            box.append(node("p",item.enabled?componentText("Включено","Enabled"):componentText("Отключено","Disabled")));
            const toggle=node("button",item.enabled?componentText("Отключить","Disable"):componentText("Включить","Enable"));
            toggle.type="button";toggle.className="action-button";
            toggle.onclick=async()=>{if(busy)return;busy=true;sync();try{await local("/api/components",{action:item.enabled?"disable":"enable",id:item.id});}catch{}finally{busy=false;sync();await readComponents();}};
            const remove=node("button",componentText("Удалить","Remove"));remove.type="button";remove.className="action-button";
            remove.onclick=async()=>{
                if(busy||!confirm(componentText("Удалить компонент "+item.id+"?","Remove component "+item.id+"?")))return;
                busy=true;sync();try{await local("/api/components",{action:"remove",id:item.id});}
                catch(e){componentsStatus.textContent=e.message==="remove_extensions_first"?componentText("Сначала удалите расширения этого модуля.","Remove this module's extensions first."):componentText("Не удалось удалить компонент.","Could not remove the component.");}
                finally{busy=false;sync();await readComponents();}
            };
            box.append(toggle,remove);host.append(box);
        }
    }
    function openComponentHistory(item){
        const dialog=$("component-history-dialog"),title=$("component-history-title"),body=$("component-history-body");
        if(!dialog||!title||!body)return;
        const language=document.documentElement.lang==="en"?"en":"ru";
        title.textContent=(item.name[language]||item.name.en)+" · "+item.id;
        body.replaceChildren();
        for(const release of item.history){
            const entry=document.createElement("section"),heading=node("h3","v"+release.version);
            entry.append(heading);
            const notes=release.notes?.[language]||release.notes?.en||"";
            if(notes)entry.append(node("p",notes));
            body.append(entry);
        }
        if(typeof dialog.showModal==="function")dialog.showModal();
    }
    function showComponents(data,localItems){
        componentsResult.replaceChildren();
        if(!data.enabled){componentsResult.append(node("p",t("component_catalog_disabled")));return;}
        if(!data.items.length){componentsResult.append(node("p",t("component_catalog_empty")));return;}
        const language=document.documentElement.lang==="en"?"en":"ru";
        const installed=new Map((localItems||[]).filter(x=>!x.damaged).map(x=>[x.id,x]));
        for(const item of data.items){
            const box=document.createElement("section"),current=installed.get(item.id);
            box.append(node("h3",item.name[language]||item.name.en));
            box.append(node("p",t(item.kind==="module"?"component_kind_module":"component_kind_extension")+" · "+item.id));
            if(item.module_id)box.append(node("p",t("component_parent")+": "+item.module_id));
            const versionButton=node("button",t("component_current")+": v"+item.current.version);
            versionButton.type="button";versionButton.className="component-version-link";
            versionButton.setAttribute("aria-haspopup","dialog");
            versionButton.onclick=()=>openComponentHistory(item);
            box.append(versionButton);
            if(item.current.notes[language])box.append(node("p",item.current.notes[language]));
            if(current)box.append(node("p",componentText(current.enabled?"Установлено":"Отключено",current.enabled?"Installed":"Disabled")+" · v"+current.version));
            const action=node("button",current?componentText("Скачать / обновить пакет","Download / update package"):componentText("Скачать пакет","Download package"));
            action.type="button";action.className="action-button";
            const parentModule=item.kind==="extension"?installed.get(item.module_id):null;
            if(item.kind==="extension"&&!parentModule){
                action.textContent=componentText("Сначала установите модуль","Install the module first");
                action.disabled=true;
            }
            action.onclick=async()=>{
                if(busy||!confirm(componentText("Скачать и проверить пакет "+item.id+" v"+item.current.version+"?","Download and verify "+item.id+" v"+item.current.version+"?")))return;
                busy=true;sync();componentsStatus.textContent=t("loading");
                try{
                    const staged=await local("/api/components",{action:"stage",id:item.id,version:item.current.version,sha256:item.current.sha256});
                    if(!confirm(componentText("Пакет проверен. Установить "+staged.id+" v"+staged.version+"?","Package verified. Install "+staged.id+" v"+staged.version+"?")))return;
                    await local("/api/components",{action:"install",id:item.id});
                    componentsStatus.textContent=componentText("Компонент установлен.","Component installed.");
                    busy=false;await readComponents();
                }catch(e){componentsStatus.textContent=e.message==="component_parent_required"?componentText("Сначала установите модуль этого расширения.","Install this extension's module first."):componentText("Не удалось скачать или проверить пакет.","Could not download or verify the package.");}
                finally{busy=false;sync();}
            };
            box.append(action);
            if(item.history.length>1){
                const historyButton=node("button",t("component_history"));
                historyButton.type="button";historyButton.className="component-history-link";
                historyButton.setAttribute("aria-haspopup","dialog");
                historyButton.onclick=()=>openComponentHistory(item);
                box.append(historyButton);
            }
            componentsResult.append(box);
        }
    }
    async function readComponents(){
        if(!componentsRead||busy)return;
        busy=true;sync();componentsResult.replaceChildren();componentsStatus.textContent=t("loading");
        try{
            const localTitle=$("components-local-title"),catalogTitle=$("components-catalog-title");
            if(localTitle)localTitle.textContent=componentText("Установленные компоненты","Installed components");
            if(catalogTitle)catalogTitle.textContent=componentText("Каталог API","API catalog");
            settings=await local("/api/settings");
            const localData=await local("/api/components");
            showLocalComponents(localData.items||[]);
            document.dispatchEvent(new CustomEvent("x4-components-changed",{detail:localData}));
            if(!settings.online){componentsStatus.textContent=t("offline");return;}
            const data=await local("/api/online/components",{});
            if(!settings.online){componentsStatus.textContent=t("offline");return;}
            showComponents(data,localData.items||[]);componentsStatus.textContent=t("online_ready");
        }catch(e){componentsStatus.textContent=t(e.message in translations?e.message:"server_unavailable");}
        finally{busy=false;sync();}
    }
    async function check(before = null) {
        if (busy || refresh.disabled) return;
        busy = true; sync(); result.replaceChildren(); next.hidden = true; cursor = null; status("loading");
        try {
            settings = await local("/api/settings");
            if (!settings.online || (kind !== "health" && !settings.model)) {status(stateLabel());return;}
            const data = await local("/api/online/" + kind, before === null ? {} : {before});
            if(!settings.online){status(stateLabel());return;}
            showItems(data); status("online_ready");
            if (kind === "updates" && data.before !== null && data.before !== undefined) {cursor = data.before;next.hidden = false;}
        } catch(e) {status(e.message in translations ? e.message : "server_unavailable");}
        finally {busy = false;sync();}
    }
    refresh.onclick = () => check();
    if(componentsRead)componentsRead.onclick=readComponents;
    next.onclick = () => {if (cursor !== null) check(cursor);};
    if (page !== "settings") refresh.dataset.i18n = "refresh_online";
    if ($("manager-settings")) $("manager-settings").onsubmit = async event => {
        event.preventDefault(); if(busy)return;
        busy = true; sync(); result.replaceChildren();
        try {
            settings = await local("/api/settings", {action:"model",model:$("printer-model").value,expected:settings.model});
            publishSettings();
            status(stateLabel());
        } catch(e) {status(e.message in translations ? e.message : "settings_write_failed");}
        finally {busy = false;sync();}
    };
    document.addEventListener("languageChanged", () => {status(message);});
    document.addEventListener("x4-settings-changed", event=>{
        const current=event.detail;
        if(!current||typeof current.online!=="boolean")return;
        const changed=settings&&(settings.online!==current.online||settings.model!==current.model);
        settings=current;
        if(changed){result.replaceChildren();cursor=null;next.hidden=true;status(stateLabel());}
        sync();
    });
    (async () => {
        try {
            await initLanguage();
            settings = await local("/api/settings");
            if ($("printer-model")) $("printer-model").value = settings.model;
            publishSettings();
            status(stateLabel()); sync();
        } catch { status("server_unavailable"); }
    })();
})();
