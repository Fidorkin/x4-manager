const cache = {};
const busy = new Set();

const intervals = {
    cpu: 5000,
    temperatures: 5000,
    memory: 5000,
    emmc: 60000,
    network: 30000,
    mcu: 15000,
    services: 15000,
    software: 0
};

const el = id => document.getElementById(id);

function num(value) {
    return new Intl.NumberFormat(currentLanguage, {
        maximumFractionDigits: 2
    }).format(value);
}

function unit(value, divisor, suffix) {
    if (value === null || value === undefined ||
        value === "" || !Number.isFinite(Number(value))) {
        return "—";
    }

    return num(Number(value) / divisor) + " " + suffix;
}

function mib(value) {
    return unit(value, 1048576, t("mib"));
}

function gib(value) {
    return unit(value, 1073741824, t("gib"));
}

function mhz(value, divisor = 1000) {
    return unit(value, divisor, t("mhz"));
}

function row(parent, name, value, css = "") {
    const line = document.createElement("div");
    line.className = "data-row";

    const left = document.createElement("span");
    left.textContent = name;

    const right = document.createElement("span");
    right.textContent = value ?? "—";
    right.className = css;

    line.append(left, right);
    parent.append(line);
}

function heading(parent, value) {
    const node = document.createElement("h3");
    node.textContent = value;
    parent.append(node);
}

function raw(parent, value) {
    const node = document.createElement("pre");
    node.textContent = value || "—";
    parent.append(node);
}

function bar(parent, name, value) {
    row(parent, name, num(value) + "%");

    const node = document.createElement("progress");
    node.max = 100;
    node.value = value;

    parent.append(node);
}

function wear(value) {
    if (!value) return t("unknown");

    return value.split(/\s+/).map(item => {
        const code = Number(item);

        if (code >= 1 && code <= 10) {
            return `${(code - 1) * 10}–${code * 10}%`;
        }

        if (code === 11) return t("exceeded");

        return t("unknown");
    }).join(" / ");
}

const renderers = {

    cpu(p, d) {
        row(p, t("model"), d.model);
        row(p, t("architecture"), d.architecture);
        row(p, t("cpu_cores"), d.cores);

        bar(p, t("cpu_usage"), d.usage);

        d.per_core.forEach((value, index) => {
            bar(p, `${t("core")} ${index}`, value);
        });

        for (const f of d.frequencies) {
            heading(p, f.policy);

            row(p, t("frequency"), mhz(f.scaling_cur_freq));
            row(p, t("minimum"), mhz(f.scaling_min_freq));
            row(p, t("maximum"), mhz(f.scaling_max_freq));
            row(p, t("governor"), f.scaling_governor);
        }
    },

    temperatures(p, d) {
        for (const sensor of d) {
            row(
                p,
                sensor.type || sensor.sensor,
                sensor.temperature === null ?
                "—" : num(sensor.temperature) + " °C"
            );
        }
    },

    emmc(p, d) {
        for (const disk of d) {
            heading(p, disk.name || disk.device);

            row(p, t("device"), disk.device);
            row(p, t("capacity"), gib(disk.size_bytes));
            row(p, t("manufactured"), disk.date);
            row(p, "Manufacturer ID", disk.manfid);
            row(p, "Life Time A / B", disk.life_time);
            row(p, t("wear"), wear(disk.life_time));
            row(p, "Pre EOL", disk.pre_eol_info);

            const code = Number(disk.pre_eol_info);

            const state = {
                1: "normal",
                2: "warning",
                3: "critical"
            }[code] || "unknown";

            row(
                p,
                t("health"),
                t(state),
                code === 1 ? "ok" :
                code === 3 ? "error" : "inactive"
            );
        }
    },

    memory(p, d) {
        heading(p, "RAM");

        row(p, t("total"), mib(d.ram.total));
        row(p, t("used"), mib(d.ram.used));
        row(p, t("available"), mib(d.ram.available));

        bar(p, "RAM", d.ram.percent);

        heading(p, "Swap");

        row(p, t("total"), mib(d.swap.total));
        row(p, t("used"), mib(d.swap.used));

        bar(p, "Swap", d.swap.percent);

        for (const z of d.zram) {
            heading(p, z.device);

            row(p, t("capacity"), mib(z.disksize));

            const algorithm =
                z.algorithm?.match(/\[(.*?)\]/)?.[1];

            row(p, t("algorithm"), algorithm);
        }
    },

    mcu(p, d) {
        for (const [name, m] of Object.entries(d.controllers)) {
            heading(p, name);

            row(p, t("controller"), m.type);
            row(p, t("version"), m.version);
            row(p, t("clock"), mhz(m.clock, 1000000));
            row(p, t("retransmit"), m.stats.bytes_retransmit);
            row(p, t("invalid_bytes"), m.stats.bytes_invalid);
        }

        heading(p, "USB Serial");

        for (const serial of d.serial) {
            row(p, serial.id, serial.device);
        }

        heading(p, t("usb_devices"));
        raw(p, d.usb.output || d.usb.error);

        heading(p, t("usb_tree"));
        raw(p, d.usb_tree.output || d.usb_tree.error);
    },

    network(p, d) {
        row(p, "Hostname", d.hostname);

        for (const [name, n] of Object.entries(d.interfaces)) {
            heading(p, name);

            row(
                p,
                t("status"),
                t(n.status.isup ? "up" : "down"),
                n.status.isup ? "ok" : "inactive"
            );

            for (const a of n.addresses) {
                const label = {
                    AF_INET: "IPv4",
                    AF_INET6: "IPv6",
                    AF_PACKET: "MAC"
                }[a.family] || a.family;

                row(p, label, a.address);
            }

            row(p, "MTU", n.status.mtu);
            row(p, t("received"), mib(n.traffic.bytes_recv));
            row(p, t("sent"), mib(n.traffic.bytes_sent));
        }

        heading(p, t("routes"));
        raw(p, d.routes.output || d.routes.error);
    },

    software(p, d) {
        const os = d.os?.match(
            /^PRETTY_NAME="?(.*?)"?$/m
        )?.[1];

        row(p, t("operating_system"), os);
        row(p, t("kernel"), d.kernel);
        row(p, "Klipper", d.klipper);
        row(p, "Klipper", t(d.klipper_state || "unknown"));
        row(p, "Moonraker", d.moonraker);
        row(p, "Moonraker API", d.moonraker_api);
        row(p, "Fluidd", d.fluidd?.version);
        row(p, "Python Linux", d.python_system);
        row(p, "Python Klipper", d.python_klipper);
        row(p, "Python Moonraker", d.python_moonraker);
        row(p, "Python Manager", d.python_manager);
        row(p, "Nginx", d.nginx);
        row(p, "X4 Manager", d.manager_version || t("unknown"));
    },

    services(p, d) {
        const table = document.createElement("table");
        table.className = "diag-table";

        const header = table.insertRow();

        for (const label of [
            t("services"),
            t("status"),
            t("autostart"),
            "PID",
            "RAM",
            t("cpu_time"),
            t("restarts")
        ]) {
            const cell = document.createElement("th");
            cell.textContent = label;
            header.append(cell);
        }

        for (const [name, s] of Object.entries(d)) {
            const tr = table.insertRow();

            const values = [
                name,
                t(s.ActiveState || "unknown"),
                t(s.UnitFileState || "unknown"),
                s.MainPID,
                mib(s.MemoryCurrent),
                unit(s.CPUUsageNSec, 1e9, t("seconds")),
                s.NRestarts
            ];

            values.forEach((value, index) => {
                const td = tr.insertCell();
                td.textContent = value ?? "—";

                if (index === 1) {
                    td.className =
                        s.ActiveState === "active" ? "ok" :
                        s.ActiveState === "failed" ? "error" :
                        "inactive";
                }
            });
        }

        p.append(table);
    }
};

function render(section) {
    const parent = el("diag_" + section);
    parent.replaceChildren();

    const data = cache[section];

    if (!data) {
        parent.textContent = t("loading");
        return;
    }

    if (data.error) {
        parent.textContent = t("unavailable");
        return;
    }

    renderers[section](parent, data);

    if (parent.childElementCount === 0) {
        parent.textContent = t("not_detected");
    }
}

async function refresh(section) {
    if (busy.has(section)) return;

    busy.add(section);

    try {
        const response = await fetch(
            "/api/diagnostics/" + section,
            { cache: "no-store" }
        );

        if (response.status === 401) {
    window.location.replace("/login");
    return;
}

        if (!response.ok) {
            throw new Error("HTTP " + response.status);
        }

        cache[section] = await response.json();

    } catch (error) {
        cache[section] = {error: true};
        console.error(section, error);

    } finally {
        busy.delete(section);
        render(section);
    }
}

async function refreshAll() {
    const button = el("refresh_all");
    button.disabled = true;

    try {
        for (const section of Object.keys(intervals)) {
            await refresh(section);
        }
    } finally {
        button.disabled = false;
    }
}

function schedule(section, interval) {
    if (!interval) return;

    setTimeout(async () => {
        try {
            if (!document.hidden) {
                await refresh(section);
            }
        } finally {
            schedule(section, interval);
        }
    }, interval);
}

document.addEventListener("languageChanged", () => {
    Object.keys(intervals).forEach(render);
});

async function start() {
    try {
        await initLanguage();
    } catch (error) {
        console.error(error);
    }

    el("refresh_all").addEventListener("click", refreshAll);

    await refreshAll();

    for (const [section, interval] of Object.entries(intervals)) {
        schedule(section, interval);
    }
}

start();
