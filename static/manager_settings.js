(() => {
    const $ = id => document.getElementById(id);
    const list = $("manager-components-list");
    const status = $("manager-components-status");
    const language = () => document.documentElement.lang === "en" ? "en" : "ru";
    let busy = false;
    const copy = {
        ru: {
            help: "Здесь можно включать, отключать и удалять установленные модули и расширения. Отключение скрывает компонент, но сохраняет его файлы.",
            catalog: "Открыть каталог модулей и расширений",
            loading: "Загрузка списка компонентов…",
            empty: "Установленных модулей и расширений пока нет.",
            module: "Модуль",
            extension: "Расширение",
            parent: "Модуль",
            enabled: "Включено",
            disabled: "Отключено",
            enable: "Включить",
            disable: "Отключить",
            remove: "Удалить",
            removeConfirm: "Полностью удалить компонент ",
            removeFirst: "Сначала вручную удалите расширения этого модуля.",
            failed: "Не удалось выполнить действие с компонентом.",
            damaged: "Компонент повреждён. Переустановите его из каталога."
        },
        en: {
            help: "Enable, disable, or remove installed modules and extensions here. Disabling hides a component while keeping its files.",
            catalog: "Open the module and extension catalog",
            loading: "Loading components…",
            empty: "No modules or extensions are installed yet.",
            module: "Module",
            extension: "Extension",
            parent: "Module",
            enabled: "Enabled",
            disabled: "Disabled",
            enable: "Enable",
            disable: "Disable",
            remove: "Remove",
            removeConfirm: "Permanently remove component ",
            removeFirst: "Remove this module's extensions manually first.",
            failed: "Could not apply the component action.",
            damaged: "Component is damaged. Reinstall it from the catalog."
        }
    };
    async function local(path, data) {
        const response = await fetch(path, data === undefined ? {cache:"no-store"} : {
            method:"POST",
            headers:{"Content-Type":"application/json","X-X4-Request":"local"},
            body:JSON.stringify(data),
            cache:"no-store"
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw Error(result.error || "request_failed");
        return result;
    }
    const button = (label, action) => {
        const element = document.createElement("button");
        element.type = "button";
        element.className = "action-button";
        element.textContent = label;
        element.addEventListener("click", action);
        return element;
    };
    async function load() {
        if (busy) return;
        const text = copy[language()];
        $("manager-components-help").textContent = text.help;
        $("manager-component-catalog").textContent = text.catalog;
        status.textContent = text.loading;
        list.replaceChildren();
        try {
            const data = await local("/api/components");
            const items = Array.isArray(data.items) ? data.items : [];
            if (!items.length) {
                status.textContent = "";
                const empty = document.createElement("p");
                empty.textContent = text.empty;
                list.append(empty);
                return;
            }
            status.textContent = "";
            for (const item of items) {
                const card = document.createElement("section");
                card.className = "installed-component";
                const heading = document.createElement("h3");
                heading.textContent = (item.name?.[language()] || item.name?.en || item.id) + " · v" + (item.version || "—");
                const meta = document.createElement("p");
                meta.textContent = (item.kind === "module" ? text.module : text.extension) + " · " + item.id;
                card.append(heading, meta);
                if (item.module_id) {
                    const parent = document.createElement("p");
                    parent.textContent = text.parent + ": " + item.module_id;
                    card.append(parent);
                }
                const state = document.createElement("p");
                state.textContent = item.damaged ? text.damaged : (item.enabled ? text.enabled : text.disabled);
                card.append(state);
                const actions = document.createElement("div");
                actions.className = "installed-component-actions";
                const setEnabled = button(item.enabled ? text.disable : text.enable, async () => {
                    await change({action:item.enabled ? "disable" : "enable", id:item.id});
                });
                setEnabled.disabled = busy || item.damaged;
                actions.append(setEnabled);
                const remove = button(text.remove, async () => {
                    if (!window.confirm(text.removeConfirm + item.id + "?")) return;
                    await change({action:"remove", id:item.id});
                });
                remove.disabled = busy || item.damaged;
                actions.append(remove);
                card.append(actions);
                list.append(card);
            }
        } catch {
            status.textContent = text.failed;
        }
    }
    async function change(payload) {
        if (busy) return;
        busy = true;
        status.textContent = copy[language()].loading;
        try {
            await local("/api/components", payload);
            await loadAfterChange();
        } catch (error) {
            status.textContent = error.message === "remove_extensions_first"
                ? copy[language()].removeFirst : copy[language()].failed;
        } finally {
            busy = false;
            await load();
        }
    }
    async function loadAfterChange() {
        const data = await local("/api/components");
        const items = Array.isArray(data.items) ? data.items : [];
        list.replaceChildren();
        if (!items.length) {
            const empty = document.createElement("p");
            empty.textContent = copy[language()].empty;
            list.append(empty);
        }
    }
    document.addEventListener("languageChanged", load);
    load();
})();
