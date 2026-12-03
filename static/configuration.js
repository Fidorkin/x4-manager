(() => {
    const $ = id => document.getElementById(id);
    const list = $("cfg-list"), filter = $("cfg-filter"), editor = $("cfg-text");
    const save = $("cfg-save"), discard = $("cfg-discard"), download = $("cfg-download"), refresh = $("cfg-refresh");
    let files = [], doc = null, busy = false, message = "loading", truncated = false;
    function status(key) { message = key; $("cfg-status").textContent = t(key); }
    function dirty() { return doc && editor.value !== doc.text.replace(/\r\n/g, "\n").replace(/\r/g, "\n"); }
    function sync() {
        list.disabled = busy; filter.disabled = busy; refresh.disabled = busy;
        editor.disabled = busy || !doc || doc.stale;
        save.disabled = busy || !doc || doc.stale || !dirty();
        discard.disabled = busy || !doc || !doc.has_draft;
        download.disabled = busy || !doc;
        $("cfg-document").hidden = !doc;
        if (doc) $("cfg-draft-state").textContent = t(doc.stale ? "draft_stale" : dirty() ? "draft_unsaved" : doc.has_draft ? "draft_saved" : "draft_none");
    }
    function populate() {
        list.replaceChildren();
        const q = filter.value.toLowerCase();
        for (const item of files) {
            if (!item.path.toLowerCase().includes(q)) continue;
            const option = document.createElement("option"); option.value = item.path;
            option.textContent = item.path + " · " + item.size + " B";
            option.disabled = !item.editable;
            list.append(option);
        }
        list.value = doc?.path || "";
    }
    async function api(name, data) {
        const path = "/api/configuration" + (name === undefined ? "" : "?path=" + encodeURIComponent(name));
        const response = await fetch(path, data === undefined ? {cache:"no-store"} : {
            method:"POST", headers:{"Content-Type":"application/json","X-X4-Request":"local"}, body:JSON.stringify(data)
        });
        if (response.status === 401) {location.replace("/login");throw Error("forbidden");}
        const json = await response.json();
        if (!response.ok) throw Error(json.error || "server_unavailable");
        return json;
    }
    function display(data) {
        doc = data; editor.value = data.text;
        $("cfg-name").textContent = data.path;
        $("cfg-macros").textContent = data.macros.join(", ") || "—";
        $("cfg-diff").textContent = data.diff === null ? t("diff_limit") : data.diff || t("diff_empty");
        list.value = data.path;
        sync();
    }
    async function run(fn) {
        if (busy) return;
        busy = true; sync(); status("loading");
        try { await fn(); status(truncated ? "cfg_list_truncated" : "cfg_ready"); }
        catch(e) {status(e.message in translations ? e.message : "server_unavailable");}
        finally {busy = false;sync();}
    }
    async function reload() {
        if (dirty() && !window.confirm(t("discard_unsaved"))) return;
        await run(async () => {
            const data = await api();
            files = data.items; truncated = data.truncated; doc = null;
            $("cfg-root").textContent = data.root; populate();sync();
            if (files.some(x => x.path === data.main && x.editable)) display(await api(data.main));
        });
    }
    list.onchange = () => {
        const path = list.value;
        if (dirty() && !window.confirm(t("discard_unsaved"))) {list.value = doc.path;return;}
        run(async () => {try {display(await api(path));} catch(e) {list.value = doc?.path || "";throw e;}});
    };
    filter.oninput = populate; editor.oninput = sync; refresh.onclick = reload;
    save.onclick = () => run(async () => display(await api(undefined, {
        action:"save", path:doc.path, root:doc.root, base_sha:doc.base_sha, revision:doc.revision, text:editor.value
    })));
    discard.onclick = () => {
        if (!doc?.has_draft || !window.confirm(t("draft_discard_question"))) return;
        run(async () => display(await api(undefined,{action:"discard",path:doc.path,root:doc.root,revision:doc.revision})));
    };
    download.onclick = () => {
        if (!doc) return;
        const text = dirty() ? editor.value : doc.text;
        const url = URL.createObjectURL(new Blob([text],{type:"text/plain;charset=utf-8"}));
        const a = document.createElement("a");a.href=url;a.download=doc.path.split("/").pop();
        document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
    };
    window.addEventListener("beforeunload", e => {if (dirty()) {e.preventDefault();e.returnValue="";}});
    document.addEventListener("languageChanged", () => {status(message);sync();if(doc)$("cfg-diff").textContent=doc.diff===null?t("diff_limit"):doc.diff||t("diff_empty");});
    initLanguage().then(reload).catch(()=>status("server_unavailable"));
})();
