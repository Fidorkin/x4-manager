const el = id => document.getElementById(id);

let lastData = null;
let connectionState = "waiting";

function text(id, value) {
    el(id).textContent = value ?? "—";
}

function row(container, name, value, css = "") {
    const line = document.createElement("div");
    line.className = "data-row";

    const left = document.createElement("span");
    left.textContent = name;

    const right = document.createElement("span");
    right.textContent = value ?? "—";
    right.className = css;

    line.append(left, right);
    container.append(line);
}

function number(value) {
    return new Intl.NumberFormat(
        currentLanguage === "ru" ? "ru-RU" : "en-US",
        { maximumFractionDigits: 2 }
    ).format(value);
}

function uptime(seconds) {
    const days = Math.floor(seconds / 86400);
    const hours = Math.floor(seconds % 86400 / 3600);
    const minutes = Math.floor(seconds % 3600 / 60);

    return `${days} ${t("days")} ${hours} ${t("hours")} ${minutes} ${t("minutes")}`;
}

function statusText(status) {
    if (!status) {
        return t("unknown");
    }

    return t(status.toLowerCase());
}

function renderConnection() {
    text("connection", "● " + t(connectionState));

    el("connection").className =
        connectionState === "connected" ? "ok" :
        connectionState === "disconnected" ? "error" :
        "inactive";
}

function render(d) {
    if (!d) {
        renderConnection();
        return;
    }

    renderConnection();

    text("hostname", d.hostname + " | " + d.ip);

    text("cpu", number(d.cpu_percent) + "%");

    text("temperature",
        d.temperature === null ?
        "—" : number(d.temperature) + " °C"
    );

    text("ram", number(d.memory.percent) + "%");

    text("ram_info",
        `${t("available")} ${number(d.memory.available)} ` +
        `${t("of")} ${number(d.memory.total)} ${t("mb")}`
    );

    if (d.disk?.available === true && Number.isFinite(d.disk.percent)) {
        text("disk", number(d.disk.percent) + "%");
        text("disk_info",
            `${t("free")} ${number(d.disk.free)} ` +
            `${t("of")} ${number(d.disk.total)} ${t("gb")}`
        );
        el("disk_bar").value = d.disk.percent;
    } else {
        text("disk", currentLanguage === "en" ? "##.##%" : "##,##%");
        text("disk_info", currentLanguage === "en" ? "No data" : "Нет данных");
        el("disk_bar").removeAttribute("value");
    }

    el("cpu_bar").value = d.cpu_percent;
    el("ram_bar").value = d.memory.percent;

    const system = el("system");
    system.replaceChildren();

    row(system, t("operating_system"), d.os);
    row(system, t("kernel"), d.kernel);
    row(system, t("architecture"), d.architecture);
    row(system, t("board"), d.board);
    row(system, "Python", d.python);
    row(system, t("cpu_cores"), d.cpu_cores);
    row(system, t("ip_address"), d.ip);
    row(system, t("uptime"), uptime(d.uptime));

    row(system, "Swap",
        `${d.swap.used} / ${d.swap.total} ${t("mb")}`
    );

    const services = el("services");
    services.replaceChildren();

    for (const [name, status] of Object.entries(d.services)) {
        row(
            services,
            name,
            statusText(status),
            status === "active" ? "ok" :
            status === "failed" ? "error" :
            "inactive"
        );
    }

    const mcu = el("mcu");
    mcu.replaceChildren();

    if (!d.mcu.length) {
        row(mcu, "USB MCU", t("not_detected"));
    }

    for (const device of d.mcu) {
        row(mcu, device.id, device.device, "ok");
    }

    const klipper = el("klipper");
    klipper.replaceChildren();

    row(
        klipper,
        t("status"),
        statusText(d.klipper.state),
        d.klipper.state === "ready" ? "ok" : "error"
    );

    row(klipper, t("version"), d.klipper.software_version);

    row(klipper, t("configuration"), d.klipper.config_file);

    row(klipper, t("message"), d.klipper.state_message);
}

async function update() {
    try {
        const response = await fetch("/api/system", {
            cache: "no-store"
        });

        if (response.status === 401) {
    window.location.replace("/login");
    return;
}

        if (!response.ok) {
            throw new Error("HTTP " + response.status);
        }

        lastData = await response.json();
        connectionState = "connected";

        render(lastData);

    } catch (error) {
        connectionState = "disconnected";
        renderConnection();
        console.error(error);

    } finally {
        setTimeout(update, 5000);
    }
}

document.addEventListener("languageChanged", () => {
    render(lastData);
});

async function start() {
    try {
        await initLanguage();
    } catch (error) {
        console.error(error);
    }

    update();
}

start();
