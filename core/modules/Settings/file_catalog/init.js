;(() => {
  const locales = /*component-locales*/;
  const tree = document.querySelector("[data-file-catalog]");
  if (!tree) return;
  const card = tree.closest(".card");
  const language = () => document.documentElement.lang;
  const t = key => (locales[language()] || locales.en)[key] || locales.en[key] || key;
  const element = (tag, cls, text) => {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const labels = new Map(), statuses = new Map();
  const toolbar = element("div", "file-toolbar");
  const readOnly = element("small", "muted");
  const refresh = element("button", "secondary-button");
  refresh.type = "button";
  toolbar.append(readOnly, refresh);
  const list = element("ul");
  tree.append(toolbar, list);
  let generation = 0;
  let started = false;
  function setStatus(container, key, retry) {
    statuses.set(container, key);
    container.replaceChildren(element("span", "", t(key)));
    if (retry) {
      const button = element("button", "secondary-button", t("retry"));
      button.type = "button";
      button.dataset.catalogRetry = "";
      button.onclick = retry;
      container.append(button);
    }
  }
  function description(row) {
    return row.description[language()] || row.description.en;
  }
  function relabel() {
    card.querySelector("h2").textContent = t("title");
    readOnly.textContent = t("readOnly");
    refresh.textContent = t("refresh");
    for (const [node, row] of labels) node.textContent = row ? description(row) : t("root");
    for (const [node, key] of statuses) {
      if (node.firstChild) node.firstChild.textContent = t(key);
      const retry = node.querySelector("[data-catalog-retry]");
      if (retry) retry.textContent = t("retry");
    }
  }
  function entry(name, row) {
    const label = element("span", "file-label");
    const filename = element("span", "file-name", name);
    const desc = element("span", "file-description", row ? description(row) : t("root"));
    labels.set(desc, row);
    label.append(filename, desc);
    const icon = element("span", "file-icon" + (!row || row.kind === "directory" ? " folder-icon" : ""),
      !row || row.kind === "directory" ? "📁" : row.kind === "link" ? "↗" : "▤");
    icon.setAttribute("aria-hidden", "true");
    return [icon, label];
  }
  function folder(name, path, row, open = false) {
    const item = element("li");
    const details = element("details");
    const summary = element("summary");
    summary.append(...entry(name, row));
    const contents = element("ul");
    details.append(summary, contents);
    item.append(details);
    let loaded = false, loading = false;
    async function load() {
      if (loaded || loading) return;
      loading = true;
      const current = generation;
      const status = element("li", "file-status");
      contents.replaceChildren(status);
      setStatus(status, "loading");
      try {
        const response = await fetch("/api/file-catalog?path=" + encodeURIComponent(path),
          {cache:"no-store",headers:{"X-X4-Catalog":"1"}});
        if (!response.ok) throw Error("request");
        const data = await response.json();
        if (!Array.isArray(data.entries)) throw Error("response");
        if (current !== generation) return;
        statuses.delete(status);
        contents.replaceChildren();
        loaded = true;
        if (!data.entries.length) {
          contents.append(status);
          setStatus(status, "empty");
        }
        for (const child of data.entries) {
          if (child.kind === "directory") contents.append(folder(child.name, child.path, child));
          else {
            const leaf = element("li", "file-entry");
            leaf.append(...entry(child.name, child));
            contents.append(leaf);
          }
        }
      } catch (_) {
        if (current === generation) setStatus(status, "error", () => { statuses.delete(status); load(); });
      } finally { loading = false; }
    }
    details.addEventListener("toggle", () => { if (details.open) load(); });
    if (open) { details.open = true; load(); }
    return item;
  }
  function reset() {
    generation++;
    labels.clear(); statuses.clear();
    list.replaceChildren(folder("x4-manager/", "", null, true));
    started = true;
  }
  refresh.onclick = reset;
  function activate() {
    if (!started && card.closest(".page")?.classList.contains("active") &&
        !card.querySelector(".card-body").hidden) reset();
  }
  new MutationObserver(relabel).observe(document.documentElement,{attributes:true,attributeFilter:["lang"]});
  new MutationObserver(activate).observe(card.closest(".page"),{attributes:true,attributeFilter:["class"]});
  new MutationObserver(activate).observe(card.querySelector(".card-body"),{attributes:true,attributeFilter:["hidden"]});
  relabel(); activate();
})();
