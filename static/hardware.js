(() => {
    const $ = id => document.getElementById(id);
    const refresh = $("hardware-refresh"), confirmButton = $("hardware-confirm");
    const result = $("hardware-result"), status = $("hardware-status");
    let report = null, busy = false, error = "";
    function node(tag, value) {const n = document.createElement(tag); n.textContent = String(value ?? "—");return n;}
    function line(container, key, value) {
        const row = document.createElement("div"); row.className = "data-row";
        row.append(node("span", t(key)), node("span", value === null || value === undefined || value === "" ? "—" : value)); container.append(row);
    }
    function renderTransfer() {
        const box=$("transfer-result");box.replaceChildren();
        const d=report?.transfer;if(!d)return;
        box.append(node("h3",t(d.situation)));
        for(const c of d.checks)line(box,c.key,c.value===null?t("unknown"):t(c.value));
        const devices=document.createElement("section");devices.append(node("h3",t("transfer_usb_candidates")));
        for(const c of d.candidates){
            const item=document.createElement("div");
            line(item,"device",c.by_id);line(item,"USB VID:PID",c.vid+":"+c.pid);
            line(item,"transfer_previous_mcu",t(c.previous?"transfer_yes":"transfer_no"));
            line(item,"transfer_configured_port",t(c.configured?"transfer_yes":"transfer_no"));
            devices.append(item);
        }
        if(!d.candidates.length)devices.append(node("p",t("not_detected")));
        if(d.inventory_truncated)devices.append(node("p",t("transfer_truncated")));
        box.append(devices,node("h3",t("transfer_steps")));
        const list=document.createElement("ol");
        for(const step of d.steps){
            const li=node("li",t(step.key));
            if(step.href){const link=node("a",t("transfer_open"));link.href=step.href;li.append(document.createTextNode(" — "),link);}
            list.append(li);
        }
        box.append(list);
    }
    function renderProfile(){
        const box=$("profile-result");box.replaceChildren();
        const p=report?.profile;if(!p)return;
        line(box,"model",p.name||t("unknown"));
        const mm=v=>v===null||v===undefined?t("unknown"):v+" mm";
        for(const a of p.axes){
            const section=document.createElement("section");section.append(node("h3",a.axis));
            line(section,"profile_nominal",mm(a.nominal));
            line(section,"profile_loaded_min",mm(a.minimum));
            line(section,"profile_loaded_max",mm(a.maximum));
            line(section,"profile_travel",mm(a.travel));
            line(section,"profile_factory_range",t("unknown"));
            line(section,"status",t(a.state));box.append(section);
        }
        if(p.source){
            const a=node("a",t("profile_source"));a.href=p.source;a.target="_blank";a.rel="noopener noreferrer";box.append(a);
        }
    }
    function render() {
        refresh.disabled = busy; confirmButton.disabled = busy || !report?.can_confirm;
        status.textContent = t(error || (busy ? "loading" : report?.status || "loading"));
        status.className = report?.status === "identity_match" ? "ok" : "inactive";
        result.replaceChildren();renderTransfer();renderProfile();
        if (!report) return;
        const s = report.snapshot, current = document.createElement("section");
        current.append(node("h2", t("hardware_current")));
        line(current, "model", report.model || t("unknown"));
        line(current, "board", s.host.model);
        line(current, "hardware_serial", s.host.serial);
        line(current, "status", t(s.klipper_state));
        line(current, "configuration", s.config_file);
        line(current, "primary_mcu", s.configured_serial);
        if (s.primary) line(current, "hardware_serial", s.primary.serial);
        for (const [axis, v] of Object.entries(s.axes)) {
            line(current, axis.toUpperCase(), (v.position_min ?? "—") + " … " + (v.position_max ?? "—") + " mm");
        }
        current.append(node("p", t("axes_not_identity")));
        result.append(current);
        const usb = document.createElement("section"); usb.append(node("h2", t("usb_devices")));
        for (const d of s.devices) {
            line(usb, "device", d.by_id); line(usb, "model", d.product);
            line(usb, "hardware_serial", d.serial);line(usb, "USB VID:PID", d.vid + ":" + d.pid);
        }
        if (!s.devices.length) usb.append(node("p", t("not_detected")));
        result.append(usb);
        const saved = document.createElement("section"); saved.append(node("h2", t("hardware_passport")));
        if (report.passport) {
            const p = report.passport;
            line(saved, "model", p.model);line(saved, "board", p.host.model);
            line(saved, "hardware_serial", p.host.serial);line(saved, "primary_mcu", p.primary.vid + ":" + p.primary.pid + " / " + p.primary.serial);
            line(saved, "confirmed_at", p.confirmed_at);
        } else saved.append(node("p", t("passport_missing")));
        for (const reason of report.reasons) saved.append(node("p", t(reason)));
        result.append(saved);
    }
    async function run(write = false) {
        if (busy) return;
        const token = report?.token;
        if (write && (!report?.can_confirm || !window.confirm(t("hardware_confirm_question")))) return;
        busy = true; error = ""; if (!write) report = null;render();
        try {
            const response = await fetch("/api/hardware", write ? {
                method:"POST", headers:{"Content-Type":"application/json","X-X4-Request":"local"},
                body:JSON.stringify({confirm:true,token})
            } : {cache:"no-store"});
            if (response.status === 401) {location.replace("/login");return;}
            const data = await response.json();
            if (!response.ok) throw Error(data.error || "server_unavailable");
            report = data;
        } catch(e) {report = null;error = e.message in translations ? e.message : "server_unavailable";}
        finally {busy = false;render();}
    }
    refresh.onclick = () => run();
    confirmButton.onclick = () => run(true);
    document.addEventListener("languageChanged", render);
    initLanguage().then(() => run()).catch(() => {error = "server_unavailable";render();});
})();
