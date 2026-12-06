// Static public preview; never bundle the Flask application or its API.
import { readFileSync, writeFileSync, mkdirSync, rmSync, copyFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const out = join(here, "dist");
const read = p => readFileSync(join(root, p), "utf8");
const version = read("app.py").match(/^VERSION = "([0-9.]+)"$/m)?.[1];
if (!version) throw Error("Manager version not found");
const assetVersion=createHash("sha256").update(["demo/visits.js","demo/demo.js","demo/menu-layout.js","demo/demo.css","static/i18n.js","static/style.css","static/card_layout.js"].map(read).join("\n")).digest("hex").slice(0,12);
const routes = [
    ["index","index","index",""],
    ["diagnostics","diagnostics","diagnostics_page",""],
    ["settings","online","settings_page","settings"],
    ["updates","online","updates_page","updates"],
    ["shops","online","shops_page","shops"],
    ["announcements","online","announcements_page","announcements"],
    ["hardware","hardware","hardware_page",""],
    ["configuration","configuration","configuration_page",""],
    ["packages","packages","packages_page",""],
    ["firmware","device_info","firmware_page","firmware"],
    ["display","device_info","display_page","display"],
    ["help","help","help_page",""],
    ["maintenance","maintenance","maintenance_page",""],
    ["manager-settings","manager_settings","manager_settings_page","manager-settings"]
];
const sidebar = read("templates/sidebar.html");

function render(template, endpoint, page, route) {
    let html = template.replace(/\{%\s*include "sidebar.html"\s*%\}/g, () => sidebar);
    html = html.replace(/\{%\s*if auth_enabled\s*%\}[\s\S]*?\{%\s*endif\s*%\}/g, "");
    html = html.replace(/\{%\s*if request\.endpoint == '([^']+)'\s*%\}([\s\S]*?)\{%\s*endif\s*%\}/g,
                        (_, name, body) => name === endpoint ? body : "");
    html = html.replace(/\{%\s*if page == '([^']+)'\s*%\}([\s\S]*?)\{%\s*endif\s*%\}/g,
                        (_, name, body) => name === page ? body : "");
    html = html.replace(/\{\{\s*'printer_model' if page == 'settings' else page\s*\}\}/g,
                        page === "settings" ? "printer_model" : page);
    html = html.replace(/\{\{\s*page\s*\}\}/g, page).replace(/\{\{\s*manager_version\s*\}\}/g, version);
    if (/\{[{%#]/.test(html)) throw Error("Unrendered template on " + route);
    html = html.replace(/<select id="extra-language"[^>]*><\/select>/g, "");
    // Only the shared translation script and the preview adapter may run.
    html = html.replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, "");
    html = html.replace(/<html lang="ru">/g,'<html lang="en">');
    html = html.replace("<body>", '<body data-demo-page="'+route+'" data-manager-version="'+version+'">');
    html = html.replace("</head>", '<link rel="stylesheet" href="/static/demo.css?v='+assetVersion+'">\n</head>');
    html = html.replace("</body>", '<script src="/static/i18n.js?v='+assetVersion+'"></script>\n<script src="/static/card_layout.js?v='+assetVersion+'"></script>\n<script src="/static/menu-layout.js?v='+assetVersion+'"></script>\n<script src="/static/demo.js?v='+assetVersion+'"></script>\n<script src="/static/visits.js?v='+assetVersion+'"></script>\n</body>');
    if (!html.includes('data-demo-page=')) throw Error("Missing demo shell");
    return html;
}

rmSync(out, {recursive:true,force:true});
mkdirSync(join(out,"static","locales"),{recursive:true});
for (const [route,template,endpoint,page] of routes) {
    const html = render(read("templates/"+template+".html"),endpoint,page,route);
    writeFileSync(join(out,route+".html"),html);
}
const extensionPages={"linux":"Linux","klipper":"Klipper","moonraker":"Moonraker","fluidd":"Fluidd","emmc":"eMMC","cpu-ram":"demo_cpu_ram","usb":"usb_devices","logs":"demo_logs","errors":"demo_errors","macros":"demo_macros","profiles":"demo_profiles","backup":"demo_backup","restore":"demo_restore","cleanup":"demo_cleanup","contribute":"contribute","printer-report":"demo_send_diagnostics"};
for(const [route,key] of Object.entries(extensionPages)){
 const template=read("templates/help.html").replace(/<main\b[^>]*>[\s\S]*?<\/main>/,()=>'<main><header><h1 data-i18n="'+key+'">'+key+'</h1></header><section><p data-i18n="demo_extension_pending">Extension preview</p><div id="extension-data"></div></section></main>');
 writeFileSync(join(out,route+".html"),render(template,"help_page","",route));
}
copyFileSync(join(root,"static/style.css"),join(out,"static/style.css"));
writeFileSync(join(out,"static/i18n.js"),read("static/i18n.js").replace('let currentLanguage = "ru";','let currentLanguage = "en";'));
copyFileSync(join(root,"static/card_layout.js"),join(out,"static/card_layout.js"));
for (const name of ["demo.js","demo.css","menu-layout.js","visits.js"]) copyFileSync(join(here,name),join(out,"static",name));
const extra = {
    ru:{demo_send_diagnostics:"Отправка диагностических данных",demo_mainboard:"Материнская плата",demo_cpu_ram:"Процессор и RAM",demo_logs:"Журналы",demo_errors:"Ошибки",demo_macros:"Макросы",demo_profiles:"Профили",demo_backup:"Резервирование",demo_restore:"Восстановление",demo_cleanup:"Очистка",demo_extension_pending:"Раздел в разработке",contribute:"Помощь в разработке",manager_settings:"Настройки менеджера",menu_order_intro:"Настройте порядок пунктов меню.",menu_order_rules:"Главная всегда находится сверху, а Настройки менеджера — внизу. Эти два пункта нельзя удалить или переместить. Остальные модули и их пункты можно менять местами перетаскиванием за значок из девяти точек.",demo_banner:"Демонстрационная версия — принтер не подключён",demo_no_data:"Нет данных",demo_disabled:"Доступно только на принтере",demo_preview:"Просмотр интерфейса",demo_example:"Пример файла",demo_no_config:"Нет данных конфигурации",demo_no_packages:"Нет данных о пакетах",demo_no_updates:"Нет данных об обновлениях",demo_no_shops:"Нет данных о магазинах",demo_no_announcements:"Нет данных об уведомлениях",demo_no_passport:"Нет данных паспорта",demo_numeric:"##,#",demo_refresh:"Данные принтера недоступны в демо-режиме"},
    en:{demo_send_diagnostics:"Send diagnostic data",demo_mainboard:"Mainboard",demo_cpu_ram:"CPU and RAM",demo_logs:"Logs",demo_errors:"Errors",demo_macros:"Macros",demo_profiles:"Profiles",demo_backup:"Backup",demo_restore:"Restore",demo_cleanup:"Cleanup",demo_extension_pending:"Section under development",contribute:"Contribute",manager_settings:"Manager settings",menu_order_intro:"Arrange the order of menu items.",menu_order_rules:"Home is always at the top and Manager Settings is always at the bottom. These two items cannot be removed or moved. Other modules and their items can be reordered by dragging the nine-dot handle.",demo_banner:"Demo version — no printer connected",demo_no_data:"No data",demo_disabled:"Available on the printer only",demo_preview:"Interface preview",demo_example:"Example file",demo_no_config:"No configuration data",demo_no_packages:"No package data",demo_no_updates:"No update data",demo_no_shops:"No shop data",demo_no_announcements:"No announcement data",demo_no_passport:"No passport data",demo_numeric:"##.#",demo_refresh:"Printer data is unavailable in demo mode"}
};
for(const lang of ["ru","en"]){
    const locale=JSON.parse(read("static/locales/"+lang+".json"));
    writeFileSync(join(out,"static","locales",lang+".json"),JSON.stringify({...locale,...extra[lang]},null,2));
}
writeFileSync(join(out,"_headers"),read("demo/headers.txt"));
writeFileSync(join(out,"404.html"),'<!doctype html><meta charset="utf-8"><title>X4 Manager — 404</title><p>404 — Page not found</p><a href="/">X4 Manager</a>');
console.log("Built "+routes.length+" public preview pages for Manager "+version);
