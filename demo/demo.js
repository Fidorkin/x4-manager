// Public preview adapter: no printer APIs, no fetch except shared locale files.
(() => {
    const $ = id => document.getElementById(id);
    const page = document.body.dataset.demoPage;
    const services = ["klipper","moonraker","nginx","makerbase-client","makerbase-webcam",
                      "makerbase-wlan0","makerbase-time-monitor","KlipperScreen","xrdp","x4-manager"];
    if(document.body.classList.contains("demo-removed")){initLanguage().catch(()=>{});return;}
    const profiles={"x4-pro":{name:"Sidewinder X4 Pro",volume:[240,240,260]},"x4-plus":{name:"Sidewinder X4 Plus",volume:[300,300,400]}};
    let profile=null;
    const stockPlus={"operating_system":"Armbian 22.05 / Debian 10 Buster","kernel":"5.16.20-rockchip64","architecture":"ARM64","board":"Makerbase MKS PI","controller":"STM32F401XC","primary_mcu":"STM32F401XC","cpu_cores":"4","Python":"3.7.3","Python Linux":"3.7.3","Python Klipper":"2.7.16","Python Moonraker":"3.7.3","Klipper":"v0.10.0-530-g3387a9c2-dirty","Moonraker":"v0.7.1-609-gbdd0222-dirty","capacity":"8 GB","display_target_service":"makerbase-client"};
    // Demo reference: shared platform assumed for Pro; software versions are illustrative.
    Object.assign(stockPlus,{"Fluidd":"v1.38.1","device":"/dev/mmcblk1","health":"OK","cpu_model":"Rockchip RK3328","ram_total":"976 MiB","Swap":"488 MiB","frequency":"1.3 GHz","USB Serial":"/dev/ttyACM0","usb_devices":"STM32F401XC","USB MCU":"STM32F401XC","Nginx":"1.22.1","display_resolution":"480 × 272","status":"Ready","configuration":"printer.cfg","version":stockPlus.Klipper,"ip_address":"192.168.1.100","uptime":"2 h 15 min"});
    const stockPro={...stockPlus};
    const stock=()=>profile===profiles["x4-plus"]?stockPlus:profile===profiles["x4-pro"]?stockPro:{};
    const limits=()=>profile===profiles["x4-plus"]?[[-6,310],[-10,310],[-5,405]]:profile===profiles["x4-pro"]?[[-6,250],[0,250],null]:[];
    const rangeText=(i)=>limits()[i]?.join(" … ")+" mm";

    const simulated=()=>document.documentElement.lang==="ru"?"Имитация":"Simulated";
    const sample=(base,range=2)=> (base+Math.random()*range).toFixed(1);
    const no = () => t("demo_no_data");
    const numeric = () => "##.#";
    const temp = () => (profile?sample(42,4):numeric())+" °C";
    const text = (id,value) => {if($(id))$(id).textContent=value;};
    function node(tag,value){const n=document.createElement(tag);n.textContent=value;return n;}
    function label(key){const ru=document.documentElement.lang==="ru";return ({cpu_model:ru?"Процессор":"CPU model",ram_total:ru?"Объём RAM":"Total RAM"})[key]||t(key); }
    function row(box,key,value){
        if(value===undefined)value=key==="cpu_temperature"?temp():profile&&key==="model"?profile.name:stock()[key]||no();
        if(!box)return;
        const line=document.createElement("div");line.className="data-row";
        line.append(node("span",label(key)),node("span",value));if(profile&&key==="Python Moonraker"){line.classList.add("demo-field-error");line.title=document.documentElement.lang==="ru"?"Ошибка Python Moonraker (демо)":"Python Moonraker error (demo)";}box.append(line);
    }
    function clear(id){const box=$(id);if(box)box.replaceChildren();return box;}
    function fields(box,keys){for(const key of keys)row(box,key);}
    function section(box,title,keys){
        if(!box)return null;
        const card=document.createElement("section");card.append(node("h2",t(title)));fields(card,keys);box.append(card);return card;
    }
    function dashboard(){
        text("hostname",profile?"mkspi":no());text("connection",profile?profile.name+" — "+simulated():t("demo_preview"));
        text("cpu",(profile?sample(12,8):numeric())+"%");text("temperature",temp());text("ram",(profile?sample(35,3):numeric())+"%");text("disk",(profile?"62.0":numeric())+"%");
        text("ram_info",t("available")+" "+(profile?"666":numeric())+" "+t("of")+" "+(profile?"976":numeric())+" "+t("mb"));
        text("disk_info",t("free")+" "+(profile?"2.5":numeric())+" "+t("of")+" "+(profile?"6.6":numeric())+" "+t("gb"));
        fields(clear("system"),["operating_system","kernel","architecture","board","Python","cpu_cores","ip_address","uptime","Swap"]);
        fields(clear("services"),services);row(clear("mcu"),"USB MCU");
        fields(clear("klipper"),["status","version","configuration","message"]);
        const footer=document.querySelector("main footer");if(footer)footer.textContent=t("demo_refresh");
    }
    function diagnostics(){
        fields(clear("diag_cpu"),["model","architecture","cpu_cores"]);row($("diag_cpu"),"cpu_usage",numeric()+"%");
        for(const key of ["frequency","minimum","maximum","governor"])row($("diag_cpu"),key);
        row(clear("diag_temperatures"),"cpu_temperature",temp());
        fields(clear("diag_emmc"),["device","capacity","manufactured","Manufacturer ID","Life Time A / B","wear","Pre EOL","health"]);
        const mem=clear("diag_memory");mem.append(node("h3","RAM"));row(mem,"total",profile===profiles["x4-plus"]?"1024 MB":no());row(mem,"used",profile===profiles["x4-plus"]?"358 MB":no());row(mem,"available",profile===profiles["x4-plus"]?"666 MB":no());row(mem,"memory",numeric()+"%");mem.append(node("h3","Swap"));fields(mem,["total","used"]);
        fields(clear("diag_mcu"),["controller","version","clock","retransmit","invalid_bytes","USB Serial","usb_devices","usb_tree"]);
        fields(clear("diag_network"),["Hostname","IPv4","IPv6","MAC","MTU","received","sent","routes"]);
        fields(clear("diag_software"),["operating_system","kernel","Klipper","Moonraker","Moonraker API","Fluidd","Python Linux","Python Klipper","Python Moonraker","Python Manager","Nginx"]);
        row($("diag_software"),"X4 Manager",document.body.dataset.managerVersion);
        const box=clear("diag_services"),table=document.createElement("table");table.className="diag-table";
        const head=table.insertRow();
        for(const key of ["services","status","autostart","PID","RAM","cpu_time","restarts"])head.append(node("th",t(key)));
        for(const name of services){const tr=table.insertRow();tr.insertCell().textContent=name;for(let i=0;i<6;i++)tr.insertCell().textContent=no();}
        box.append(table);
    }
    function hardware(){
        text("hardware-status",no());
        const box=clear("hardware-result");
        const current=section(box,"hardware_current",["model","board","hardware_serial","status","configuration","primary_mcu"]);
        for(const [i,axis] of ["X","Y","Z"].entries())row(current,axis,limits()[i]?rangeText(i):"### … ### mm");
        section(box,"usb_devices",["device","model","hardware_serial","USB VID:PID"]);
        section(box,"hardware_passport",["model","board","hardware_serial","primary_mcu","confirmed_at"]);
        const profile=clear("profile-result");for(const [i,axis] of ["X","Y","Z"].entries()){const card=section(profile,axis,[]);const bounds=limits()[i];row(card,"profile_loaded_min",bounds?bounds[0]+" mm":no());row(card,"profile_loaded_max",bounds?bounds[1]+" mm":no());row(card,"profile_travel",bounds?(bounds[1]-bounds[0])+" mm":no());row(card,"profile_factory_range",bounds?rangeText(i):no());row(card,"status");row(card,"profile_nominal",selectedProfile()?.volume[i] ? selectedProfile().volume[i]+" mm":"### mm");}
        fields(clear("transfer-result"),["transfer_saved_model","transfer_selected_model","transfer_previous_mcu","transfer_configured_port","transfer_host_serial","transfer_klipper","transfer_usb_candidates","transfer_steps"]);
    }
    function device(){
        text("device-status",no());
        const box=clear("device-result");
        if(page==="firmware"){
            section(box,"Klipper",["version","status"]);
            section(box,"connected_mcu",["controller","version","clock","build_info"]);
            section(box,"usb_devices",["device","model","USB VID:PID"]);
            $("fw-package").replaceChildren(node("option",no()));text("fw-status",no());
            fields(clear("fw-result"),["model","controller","fw_current","fw_usb","fw_host_klipper","fw_board_revision","fw_bootloader"]);
        }else{
            section(box,"services",["makerbase-client","KlipperScreen","lightdm","makerbase-webcam","makerbase-time-monitor"]);
            section(box,"display_connectors",["status","display_modes"]);
            section(box,"Framebuffer",["device","display_modes"]);
            $("display-package").replaceChildren(node("option",no()));text("display-status",no());
            fields(clear("display-result"),["model","architecture","display_os_id","display_os_version","board","display_target_service","display_screen_model","display_resolution"]);
        }
    }
    function configuration(){
        text("cfg-status",no());text("cfg-root",no());
        const list=$("cfg-list");list.replaceChildren();
        const option=node("option","printer.cfg — "+t("demo_example"));option.selected=true;list.append(option);
        $("cfg-document").hidden=false;
        text("cfg-name","printer.cfg — "+t("demo_example"));text("cfg-draft-state",no());
        $("cfg-text").placeholder=t("demo_no_config");
        text("cfg-macros",no());text("cfg-diff",no());
        const readiness=clear("preflight-result");
        fields(readiness,["preflight_identity","preflight_drafts","preflight_structure","preflight_klipper","preflight_print","preflight_idle","preflight_sd","preflight_pause","preflight_queue","preflight_heaters"]);
        row(readiness,"preflight_heater",temp());
        fields(clear("plan-result"),["model","check_files","plan_before","plan_after","plan_token"]);
        fields(clear("simulation-result"),["check_files","simulation_changes","simulation_apply","simulation_rollback","simulation_journal_recovery"]);
        text("loaded-status",no());fields(clear("loaded-result"),["status","restart_server_state","restart_config_sha","restart_sections","restart_pending","restart_warning_count"]);
        text("history-status",no());fields(clear("history-list"),["model","plan_token","preflight_checked","status"]);
    }
    function online(){
        text("online-state",no());
        if(page==="settings"){
            const model=$("printer-model");
            if(model)model.options[0].textContent=no();
            fields(clear("online-result"),["X4 API","status"]);
            text("feedback-last",t("feedback_last")+": "+no());text("feedback-status",no());text("feedback-report-status",no());
        }else{
            const box=clear("online-result");
            box.append(node("p",t("demo_no_"+page)));
            if(page==="updates"){
                text("versions-status",no());const versions=clear("versions-current");row(versions,"X4 Manager",document.body.dataset.managerVersion);fields(versions,["model","versions_cfg","versions_macros","versions_firmware","versions_display"]);$("versions-package").replaceChildren(node("option",no()));text("versions-result",no());
                text("system-update-status",no());const sys=clear("system-update-result");
                row(sys,"X4 Manager",document.body.dataset.managerVersion);
                fields(sys,["system_update_component","system_update_status_available","system_update_in_progress"]);
                for(const name of ["operating_system","Klipper","Moonraker","Fluidd"])section(sys,name,["system_update_installed","system_update_cached_remote","status"]);
            }
        }
    }
    // Simulate the mode locally without contacting printer APIs.
    const modeButton=$("mode-switch"),modeDialog=$("mode-dialog"),modeStats=$("mode-statistics");
    let demoOnline=true,demoStats=true;
    try{demoOnline=localStorage.getItem("x4_demo_online")!=="false";demoStats=localStorage.getItem("x4_demo_stats")!=="false";}catch{}
    function paintMode(){
        modeButton.disabled=false;modeButton.dataset.mode=demoOnline?"online":"offline";
        modeButton.textContent=demoOnline?"ONLINE":"OFFLINE";
        modeButton.title=t(demoOnline?"mode_online_hint":"mode_offline_hint");
        modeButton.setAttribute("aria-label",modeButton.title);
        modeButton.setAttribute("aria-pressed",String(demoOnline));
        document.body.classList.toggle("demo-offline",!demoOnline);
        if($("online-state"))$("online-state").textContent=modeButton.textContent;
    }
    function saveMode(value){
        demoOnline=value;
        try{localStorage.setItem("x4_demo_online",String(value));localStorage.setItem("x4_demo_stats",String(demoStats));}catch{}
        paintMode();document.dispatchEvent(new Event("demoModeChanged"));
    }
    const offlineDialog=document.createElement("dialog");offlineDialog.className="mode-dialog";offlineDialog.id="demo-offline-dialog";
    const offlineTitle=node("h2",""),offlineNote=node("p",""),offlineActions=document.createElement("div");
    offlineActions.className="mode-dialog-actions";
    const offlineCancel=node("button",""),offlineApply=node("button","");
    for(const b of [offlineCancel,offlineApply]){b.type="button";b.className="action-button";}
    offlineActions.append(offlineCancel,offlineApply);offlineDialog.append(offlineTitle,offlineNote,offlineActions);document.body.append(offlineDialog);
    offlineCancel.onclick=()=>offlineDialog.close();
    offlineApply.onclick=()=>{saveMode(false);offlineDialog.close();};
    modeButton.addEventListener("click",event=>{
        event.preventDefault();event.stopImmediatePropagation();
        if(demoOnline){offlineTitle.textContent=document.documentElement.lang==="ru"?"Включение OFFLINE":"Enable OFFLINE";offlineNote.textContent=t("mode_confirm_offline");offlineCancel.textContent=document.documentElement.lang==="ru"?"Отмена":"Cancel";offlineApply.textContent="OFFLINE";offlineDialog.showModal();return;}
        modeStats.checked=demoStats;modeDialog.returnValue="";
        modeDialog.showModal();
    },true);
    modeDialog.addEventListener("close",()=>{if(modeDialog.returnValue==="online"){demoStats=modeStats.checked;saveMode(true);}});
    modeDialog.querySelector("form").addEventListener("submit",event=>{event.preventDefault();event.stopPropagation();modeDialog.close(event.submitter?.value||"cancel");});
    function selectedProfile(){try{return profiles[localStorage.getItem("x4_demo_printer")]||null;}catch{return null;}}
    window.X4DemoOpenUpdates=function(items,inline){
        if(!demoOnline)return;
        const ru=document.documentElement.lang==="ru";
        const dialog=document.createElement("dialog");dialog.className="mode-dialog demo-update-dialog";
        const newModule=items.some(x=>x.newModule);const title=node("h2",newModule?(ru?"Доступен новый модуль":"New module available"):(ru?"Доступны обновления":"Updates available"));
        const info=node("p",items.map(x=>x.name).join(", "));
        const details=node("p",newModule?(ru?"Модуль Справка: инструкции и помощь в разработке.":"Help module: instructions and contribution to development."):ru?"Новая версия: исправления ошибок, улучшение стабильности и совместимости. Демонстрационное обновление.":"New version: bug fixes, stability and compatibility improvements. Demonstration update.");
        const actions=document.createElement("div");actions.className="mode-dialog-actions demo-update-actions";
        const download=node("button",ru?"Загрузить":"Download"),install=node("button",ru?"Установить":"Install"),close=node("button",ru?"Закрыть":"Close");
        for(const b of [download,install,close]){b.type="button";b.className="action-button";}
        download.classList.add("demo-download-progress");install.disabled=true;
        let timer=null,done=false,installed=false;install.classList.add("demo-install-progress");
        download.onclick=()=>{
            if(timer||done||!demoOnline)return;
            download.disabled=true;close.textContent=ru?"Отменить":"Cancel";
            const start=performance.now();
            const tick=()=>{const p=Math.min(100,Math.floor((performance.now()-start)/30));download.style.setProperty("--download-progress",p+"%");download.textContent=(ru?"Загрузка":"Downloading")+" "+p+"%";download.setAttribute("aria-label",download.textContent);
                if(p>=100){clearInterval(timer);timer=null;done=true;download.textContent=ru?"Загружено 100%":"Downloaded 100%";install.disabled=false;close.textContent=ru?"Закрыть":"Close";}
            };tick();timer=setInterval(tick,30);
        };
        install.onclick=()=>{
            if(!done||!demoOnline||timer||installed)return;
            install.disabled=true;close.disabled=true;
            const start=performance.now();
            const tick=()=>{const p=Math.min(100,Math.floor((performance.now()-start)/30));install.style.setProperty("--download-progress",p+"%");install.textContent=(ru?"Установка":"Installing")+" "+p+"%";
                if(p>=100){
                    clearInterval(timer);timer=null;installed=true;close.disabled=false;
                    const reportFails=items.some(x=>x.href==="/errors");
                    const failed=items.some(x=>x.href==="/emmc")||reportFails;
                    const successful=items.filter(x=>x.href!=="/emmc"&&x.href!=="/errors").map(x=>x.href);
                    if(successful.length)window.X4DemoMarkInstalled?.(successful);
                    if(failed){
                        install.textContent=ru?"Ошибка установки":"Installation failed";
                        install.classList.add("demo-install-failed");
                        details.textContent=ru?"Не удалось установить обновление. Отправьте отчёт об ошибке.":"The update could not be installed. Send an error report.";
                        download.classList.remove("demo-download-progress");download.classList.add("demo-report-ready");download.style.removeProperty("--download-progress");download.removeAttribute("aria-label");download.disabled=false;download.textContent=ru?"Отправить отчёт":"Send report";
                        download.onclick=()=>{if(!demoOnline||download.disabled)return;download.disabled=true;if(reportFails){download.classList.add("demo-report-failed");download.textContent=ru?"Не удалось отправить отчёт":"Report failed to send";details.textContent=ru?"Демонстрационная ошибка отправки отчёта.":"Simulated report submission failure.";return;}download.classList.add("demo-report-sent");download.textContent=ru?"Отчёт отправлен":"Report sent";details.textContent=ru?"Демонстрационный отчёт отправлен. Реальные данные не передавались.":"Demo report sent. No real data was transmitted.";};
                    }else{
                        install.textContent=ru?"Установлено":"Installed";
                        details.textContent=ru?"Демонстрационная установка завершена. Реальные файлы не изменены.":"Demo installation complete. No real files were changed.";setTimeout(()=>{if(dialog.open)dialog.close();render();},500);
                    }
                }
            };tick();timer=setInterval(tick,30);
        };
        dialog.addEventListener("cancel",event=>{if(close.disabled)event.preventDefault();});
        close.onclick=()=>dialog.close();dialog.addEventListener("close",()=>{if(timer)clearInterval(timer);dialog.remove();},{once:true});
        actions.append(download,install,close);if(inline){close.remove();inline.append(actions);return;}dialog.append(title,info,details,actions);document.body.append(dialog);dialog.showModal();
    };
    function paintCardStatuses(){
        const ru=document.documentElement.lang==="ru";
        const labels={unknown:ru?"Информация об обновлениях недоступна (офлайн)":"Update information unavailable (offline)",none:ru?"Обновлений нет":"No updates",error:ru?"Расширение работает некорректно":"Extension is not working correctly",update:ru?"Доступны обновления":"Updates available"};
        for(const heading of document.querySelectorAll("main .card-heading,main .extension-preview-heading")){
            let button=heading.querySelector(".demo-card-status");
            if(!button){
                button=document.createElement("button");button.type="button";button.className="demo-card-status";button.dataset.layoutControl="true";
                button.innerHTML='<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.3 3.9 2.4 18a2 2 0 0 0 1.7 3h15.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4m0 4h.01"/></svg><span class="demo-card-status-tip" role="tooltip"></span>';
                button.addEventListener("click",event=>{event.stopPropagation();if(button.dataset.status==="update"){window.X4DemoOpenUpdates([{href:heading.closest("[data-extension-href]")?.dataset.extensionHref,name:heading.querySelector("h2,h3")?.textContent||"Extension"}]);return;}const open=button.classList.contains("is-open");document.querySelectorAll(".demo-card-status.is-open").forEach(b=>b.classList.remove("is-open"));button.classList.toggle("is-open",!open);});
                heading.append(button);
            }
            const extension=heading.closest("[data-extension-href]");let status=extension?window.X4DemoExtensionStatus(extension.dataset.extensionHref):heading.closest("section")?.dataset.extensionStatus||"none";if(!selectedProfile()&&status==="update")status="none";if(!demoOnline&&status!=="error")status="unknown";
            let inline=heading.querySelector(".demo-inline-update");
            if(status==="update"&&extension&&!inline){
                inline=document.createElement("span");inline.className="demo-inline-update";button.before(inline);
                window.X4DemoOpenUpdates([{href:extension.dataset.extensionHref,name:heading.querySelector("h2,h3")?.textContent||"Extension"}],inline);
                for(const control of inline.querySelectorAll("button"))control.dataset.layoutControl="true";
            }
            if(inline){inline.hidden=status==="unknown";if(status==="none")inline.remove();}
            let actions=heading.querySelector(".demo-error-actions");
            if(status!=="error"){if(actions)actions.remove();}
            else{
                if(!actions){
                    actions=document.createElement("span");actions.className="demo-error-actions";
                    for(const kind of ["fix","report"]){
                        const wrap=document.createElement("span");wrap.className="demo-error-action-wrap";wrap.dataset.kind=kind;
                        const action=document.createElement("button");action.type="button";action.dataset.layoutControl="true";action.className="demo-error-action";
                        const hint=document.createElement("span");hint.className="demo-card-status-tip";hint.setAttribute("role","tooltip");
                        wrap.append(action,hint);actions.append(wrap);
                        action.addEventListener("click",event=>{
                            event.stopPropagation();if(!demoOnline)return;
                            const ru=document.documentElement.lang==="ru";
                            const dialog=document.createElement("dialog");dialog.className="mode-dialog";
                            const title=node("h2",kind==="fix"?(ru?"Исправить":"Repair"):(ru?"Отправить отчёт":"Send report"));
                            const message=node("p",kind==="fix"?(ru?"Демонстрационный режим: исправление не выполняется.":"Demo mode: no repair is performed."):(ru?"Демонстрационный режим: отчёт не отправляется.":"Demo mode: no report is sent."));
                            const close=node("button",ru?"Закрыть":"Close");close.type="button";close.onclick=()=>dialog.close();dialog.append(title,message,close);document.body.append(dialog);dialog.addEventListener("close",()=>dialog.remove(),{once:true});dialog.showModal();
                        });
                    }
                    heading.insertBefore(actions,button);
                }
                for(const wrap of actions.children){
                    const report=wrap.dataset.kind==="report",action=wrap.querySelector("button"),hint=wrap.querySelector(".demo-card-status-tip");
                    const caption=report?(ru?"Отправить отчёт":"Send report"):(ru?"Исправить":"Repair");
                    if(action.textContent!==caption)action.textContent=caption;
                    const blocked=!demoOnline;action.disabled=blocked;wrap.classList.toggle("is-disabled",blocked);wrap.tabIndex=blocked?0:-1;
                    const message=ru?"Недоступно в офлайн-режиме":"Unavailable in offline mode";if(hint.textContent!==message)hint.textContent=message;
                }
            }
            button.dataset.status=labels[status]?status:"none";button.setAttribute("aria-label",labels[button.dataset.status]);const tip=button.querySelector("span");if(tip.textContent!==labels[button.dataset.status])tip.textContent=labels[button.dataset.status];
        }
    }
    document.addEventListener("click",()=>document.querySelectorAll(".demo-card-status.is-open").forEach(b=>b.classList.remove("is-open")));
    const cardObserver=new MutationObserver(()=>paintCardStatuses());
    cardObserver.observe(document.querySelector("main"),{childList:true,subtree:true});
    function paintKlipperLatest(latest){
        const ru=document.documentElement.lang==="ru";
        latest.lastElementChild.textContent=demoOnline?"v0.13.0 (demo)".replace("(demo)",ru?"(демо)":"(demo)"):(ru?"Недоступно в офлайн-режиме":"Unavailable in offline mode");
        latest.classList.toggle("is-offline",!demoOnline);
    }
    function renderPrinterReport(content){
        const ru=document.documentElement.lang==="ru",L=(a,b)=>ru?a:b;
        const choices=[
          ["Модель принтера и ревизии плат","Printer model and board revisions"],
          ["Версии Linux, ядра и Python","Linux, kernel and Python versions"],
          ["Версии Klipper, Moonraker, Fluidd и X4 Manager","Klipper, Moonraker, Fluidd and X4 Manager versions"],
          ["Тип MCU и версия прошивки","MCU type and firmware version"],
          ["Процессор, оперативная память и eMMC","CPU, RAM and eMMC"],
          ["Экран и подключённые USB-устройства (без серийных номеров)","Display and USB devices (without serial numbers)"],
          ["Состояние служб и коды ошибок","Service status and error codes"],
          ["Журнал Klipper (очищенный)","Klipper log (redacted)"],
          ["Журнал Moonraker (очищенный)","Moonraker log (redacted)"],
          ["Журнал X4 Manager (очищенный)","X4 Manager log (redacted)"]
        ];
        content.append(node("p",L("Выберите данные, которыми хотите поделиться с разработчиком. Пароли, ключи, IP-адреса и серийные номера не включаются.","Choose the data you want to share with the developer. Passwords, keys, IP addresses and serial numbers are excluded.")));
        const list=document.createElement("div");list.className="demo-report-options";
        const checks=choices.map(pair=>{const label=document.createElement("label");const check=document.createElement("input");check.type="checkbox";check.checked=true;check.dataset.layoutControl="true";label.append(check,document.createTextNode(L(...pair)));list.append(label);return check;});
        const send=node("button",L("Отправить данные","Send data"));send.type="button";send.className="action-button";send.dataset.layoutControl="true";
        const note=node("p","");note.className="demo-report-note";
        const sync=()=>{const online=localStorage.getItem("x4_demo_online")!=="false";const connected=!!selectedProfile();send.disabled=!online||!connected||!checks.some(x=>x.checked);note.textContent=!online?L("Недоступно в офлайн-режиме","Unavailable in offline mode"):!connected?L("Принтер не подключён","Printer not connected"):L("Демо: реальные данные не отправляются.","Demo: no real data is sent.");};
        checks.forEach(x=>x.addEventListener("change",sync));send.onclick=()=>{note.textContent=L("Демонстрационная отправка завершена. Реальные данные не переданы.","Demo submission completed. No real data was transmitted.");};
        document.addEventListener("demoModeChanged",()=>{if(content.isConnected)sync();});content.append(list,send,note);sync();
    }
    function renderModuleCards(){
        const module=window.X4DemoModule?.();if(!module)return false;
        const main=document.querySelector("main");if(!main)return false;
        const header=document.createElement("header");header.append(node("h1",module.name));
        const board=document.createElement("div");board.className="card-board";
        const columns=[0,1].map(()=>{const col=document.createElement("div");col.className="card-column";board.append(col);return col;});
        const keys={"/linux":["operating_system","kernel","architecture","Python Linux"],"/klipper":["Klipper"],"/moonraker":["Moonraker","Python Moonraker"],"/fluidd":["Fluidd"],"/firmware":["controller","primary_mcu"],"/emmc":["capacity","device","health"],"/display":["display_target_service","display_resolution"],"/hardware":["model","board","primary_mcu"],"/cpu-ram":["cpu_model","cpu_cores","architecture","frequency","ram_total","Swap"],"/usb":["USB Serial","usb_devices"],"/diagnostics":["status","cpu_temperature","ip_address","uptime"],"/settings":["model"]};
        module.items.forEach((item,i)=>{const card=document.createElement("section");card.className="card";card.dataset.extensionHref=item.href;card.dataset.extensionStatus=window.X4DemoExtensionStatus?.(item.href)||"none";const heading=document.createElement("div");heading.className="card-heading";heading.append(node("h2",item.name));const content=document.createElement("div");content.className="card-content";if(item.href==="/printer-report")renderPrinterReport(content);else if(keys[item.href])fields(content,keys[item.href]);else content.append(node("p",t("demo_extension_pending")));if(item.href==="/klipper"&&selectedProfile()&&window.X4DemoExtensionStatus("/klipper")==="none"){const ru=document.documentElement.lang==="ru";row(content,ru?"Последняя версия":"Latest version","");const latest=content.lastElementChild;latest.classList.add("demo-klipper-latest");paintKlipperLatest(latest);}card.append(heading,content);columns[i%2].append(card);});
        main.replaceChildren(header,board);return true;
    }

    function renderHome(){
        const ru=document.documentElement.lang==="ru", L=(a,b)=>ru?a:b;
        const main=document.querySelector("main");
        const art=(kind)=>{const shapes={
          printer:'<rect x="28" y="12" width="104" height="78" rx="5"/><path d="M40 77V23h80v54M40 44h80M80 44v12l-6 7h12l-6-7M35 78h90M45 90v6m70-6v6"/><rect x="106" y="66" width="17" height="10" rx="2"/>',
          network:'<rect x="15" y="25" width="48" height="58" rx="5"/><path d="M25 38h28M25 48h28M25 58h18M63 54h30"/><rect x="93" y="34" width="52" height="40" rx="4"/><path d="M103 45h32M103 55h25M103 65h18"/>',
          ssh:'<rect x="12" y="14" width="136" height="78" rx="5"/><path d="M12 30h136M26 44l9 8-9 8M43 60h24M25 22h2m7 0h2m7 0h2"/><path d="M82 44h48M82 54h37M82 64h43"/>',
          browser:'<rect x="12" y="14" width="136" height="78" rx="5"/><path d="M12 31h136M22 22h3m6 0h3m6 0h3M42 31v61"/><rect x="50" y="40" width="42" height="19" rx="2"/><rect x="99" y="40" width="40" height="19" rx="2"/><rect x="50" y="66" width="89" height="17" rx="2"/>',
          usb:'<rect x="38" y="30" width="65" height="48" rx="8"/><path d="M103 42h24v24h-24M111 48v12m8-12v12M50 54h30"/>',
          emmc:'<rect x="45" y="24" width="70" height="60" rx="5"/><rect x="58" y="37" width="44" height="34" rx="3"/><path d="M55 16v8m16-8v8m18-8v8m16-8v8M55 84v8m16-8v8m18-8v8m16-8v8"/>',
          recovery:'<path d="M39 42a42 42 0 1 1 1 34M39 42V20m0 22h22"/><path d="M80 35v24l16 9"/>'
        };return '<svg viewBox="0 0 160 108" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round">'+shapes[kind]+'</svg>';};
        const step=(n,kind,title,desc,extra="")=>'<div class="demo-guide-step"><div class="demo-guide-art">'+art(kind)+'</div><div><h3>'+n+'. '+title+'</h3><p>'+desc+'</p>'+extra+'</div></div>';
        const method=(kind,title,desc)=>'<div class="demo-guide-method">'+art(kind)+'<div><h3>'+title+'</h3><p>'+desc+'</p><small>'+L("В разработке","In development")+'</small></div></div>';
        main.innerHTML='<div class="card-board demo-home-guide">'+
        '<section class="card demo-guide-card"><h2>'+L("О проекте","About the project")+'</h2><div class="demo-guide-intro"><div class="demo-guide-art">'+art("printer")+'</div><div><p>'+L("X4 Manager — локальный веб-интерфейс для обслуживания, настройки и обновления 3D-принтеров Artillery Sidewinder X4 Pro и X4 Plus. Он создаётся, чтобы упростить работу с Linux, Klipper, Moonraker, Fluidd, прошивками, экраном и eMMC из одного места.","X4 Manager is a local web interface for maintaining, configuring and updating Artillery Sidewinder X4 Pro and X4 Plus 3D printers. It is designed to simplify management of Linux, Klipper, Moonraker, Fluidd, firmware, display and eMMC from one place.")+'</p><p>'+L("Manager дополняет Fluidd, а не заменяет его. В офлайн-режиме локальные функции остаются доступны; проверка и загрузка обновлений требуют интернета.","Manager complements Fluidd rather than replacing it. Local functions remain available offline; checking and downloading updates requires internet access.")+'</p></div></div></section>'+
        '<section class="card demo-guide-card"><h2>'+L("Возможности проекта","Project features")+'</h2><ul>'+L("<li>Диагностика системы и оборудования.</li><li>Управление версиями программ и прошивок.</li><li>Настройка макросов и конфигураций Klipper.</li><li>Планируемая адаптация системы при переносе eMMC между принтерами.</li><li>Управление через браузер компьютера или телефона.</li>","<li>System and hardware diagnostics.</li><li>Software and firmware version management.</li><li>Klipper macro and configuration management.</li><li>Planned system adaptation when moving eMMC between printers.</li><li>Management through a computer or phone browser.</li>")+'</ul></section>'+
        '<section class="card demo-guide-card"><h2>'+L("Установка через SSH (Online Installer)","Installation via SSH (Online Installer)")+'</h2><p class="demo-guide-notice">'+L("Предварительная инструкция. Публичный установщик ещё не готов; не выполняйте команды установки до выхода проверенного релиза.","Preliminary guide. The public installer is not ready yet; do not run installation commands until a tested release is available.")+'</p>'+
        step(1,"printer",L("Подготовьте принтер","Prepare the printer"),L("Включите X4 Pro или X4 Plus, завершите печать и подключите принтер к локальной сети.","Turn on the X4 Pro or X4 Plus, finish any print and connect the printer to your local network."))+
        step(2,"network",L("Узнайте IP-адрес","Find the IP address"),L("Посмотрите IP-адрес в настройках сети принтера или в списке устройств роутера. Компьютер или телефон должен быть в той же сети.","Find the IP address in the printer network settings or router device list. Your computer or phone must be on the same network."))+
        step(3,"ssh",L("Подключитесь через SSH","Connect via SSH"),L("На Windows откройте PuTTY, введите IP-адрес принтера, выберите SSH и порт 22. На телефоне используйте SSH-клиент. Войдите под своей учётной записью принтера.","On Windows, open PuTTY, enter the printer IP address, select SSH and port 22. On a phone, use an SSH client. Sign in with your printer account."),'<a href="https://www.chiark.greenend.org.uk/~sgtatham/putty/latest.html" target="_blank" rel="noopener">PuTTY</a>')+
        step(4,"ssh",L("Установите X4 Manager","Install X4 Manager"),L("После публикации проверенного установщика здесь появится команда для PuTTY. Установщик должен проверить совместимость принтера и установить Manager без замены всей системы.","After a tested installer is published, its PuTTY command will appear here. The installer should check printer compatibility and install Manager without replacing the entire system."))+
        step(5,"browser",L("Откройте Manager в браузере","Open Manager in your browser"),L("После успешной установки откройте адрес, который покажет установщик. Дальнейшее обслуживание планируется выполнять через веб-интерфейс.","After successful installation, open the address displayed by the installer. Further maintenance is intended to be performed through the web interface."))+'</section>'+
        '<section class="card demo-guide-card"><h2>'+L("Другие способы установки","Other installation methods")+'</h2>'+
        method("usb","USB Installer",L("Установка с USB-флешки без извлечения eMMC. Требуется проверка загрузки на обоих принтерах.","Installation from a USB drive without removing eMMC. Boot support must be tested on both printers."))+
        method("emmc","eMMC Image",L("Запись готового образа на eMMC с помощью совместимого адаптера. Универсальный образ пока не опубликован.","Write a prepared image to eMMC using a compatible adapter. A universal image has not been published yet."))+
        method("recovery","Recovery Mode",L("Восстановление системы при невозможности обычной загрузки. Способ подключения и восстановления ещё проверяется.","Recover the system when normal boot is unavailable. Connection and recovery procedures still require testing."))+'</section></div>';
        // Use the same card heading/content structure as other demo modules.
        for(const card of main.querySelectorAll(".demo-home-guide > .demo-guide-card")){
            const title=card.querySelector(":scope > h2");
            if(!title)continue;
            const heading=document.createElement("div");heading.className="card-heading";
            const content=document.createElement("div");content.className="card-content";
            card.insertBefore(heading,title);heading.append(title);
            while(heading.nextSibling)content.append(heading.nextSibling);
            card.append(content);
        }
        const board=main.querySelector(".demo-home-guide");
        const cards=Array.from(board.children);
        const columns=[0,1].map(()=>{const column=document.createElement("div");column.className="card-column";return column;});
        cards.forEach((card,index)=>columns[index%2].append(card));
        board.replaceChildren(...columns);
    }

    function render(){
        profile=selectedProfile();
        if(page==="index"){renderHome();paintMode();return;}
        if(renderModuleCards()){paintMode();paintCardStatuses();return;}
        if(page==="index")dashboard();
        else if(page==="diagnostics")diagnostics();
        else if(page==="hardware")hardware();
        else if(page==="firmware"||page==="display")device();
        else if(page==="configuration")configuration();
        else if(page==="packages"){
            text("packages-status",no());text("packages-list",t("demo_no_packages"));
            text("catalog-status",no());const catalog=clear("catalog-result");for(const model of ["Sidewinder X4 Pro","Sidewinder X4 Plus"])section(catalog,model,["catalog_stock","catalog_mod","catalog_unclassified"]);
            fields(clear("manager-update-result"),["plan_before","plan_after","check_files","status"]);
            $("package-import-panel").hidden=false;
            text("package-import-status",no());text("package-bundle-summary",no());text("package-preview-text",no());text("package-preview-diff",no());
            for(const id of ["package-member","package-target"]){const list=$(id);list.replaceChildren(node("option",no()));}
        }
        else if(page==="maintenance"){
            text("maintenance-status",no());
            const box=clear("maintenance-result");
            section(box,"maintenance_identity",["model","preflight_identity"]);
            section(box,"maintenance_runtime",["preflight_print","preflight_idle","preflight_queue","preflight_heaters"]);
            section(box,"maintenance_configuration",["maintenance_current_cfg","preflight_drafts","preflight_structure"]);
            section(box,"restart_title",["restart_connection","restart_ready","restart_config","restart_pending","restart_warnings"]);
            section(box,"system_update_title",["maintenance_update_idle","operating_system","Klipper","Moonraker","Fluidd"]);
            section(box,"maintenance_storage",["maintenance_free_space"]);
        }else if(page==="manager-settings"){
            window.X4DemoRefreshModuleCatalog?.();
        }else if($("extension-data")){
 const box=clear("extension-data");
 const keys={linux:["operating_system","kernel","architecture","Python Linux"],klipper:["Klipper"],moonraker:["Moonraker","Python Moonraker"],fluidd:["Fluidd"],emmc:["capacity","device","health"],"cpu-ram":["board","cpu_cores","architecture"],usb:["controller","USB Serial","usb_devices"]};
 fields(box,keys[page]||[]);
 }else if(page!=="help")online();
        // Keep only navigation and language controls interactive.
        for(const control of document.querySelectorAll("main button, main input, main select, main textarea")){
            if(control.dataset.layoutControl==="true")continue;
            control.disabled=true;control.title=t("demo_disabled");
        }
        for(const progress of document.querySelectorAll("progress")){if(profile){const value=Number.parseFloat(progress.parentElement?.textContent?.match(/([0-9.]+)%/)?.[1]);progress.value=Number.isFinite(value)?value:35;}else progress.removeAttribute("value");}
        paintMode();paintCardStatuses();
    }
    document.addEventListener("submit",event=>event.preventDefault());
    document.addEventListener("languageChanged",render);
    document.addEventListener("demoPrinterChanged",render);
    document.addEventListener("demoModeChanged",()=>{paintCardStatuses();const latest=document.querySelector(".demo-klipper-latest");if(latest)paintKlipperLatest(latest);});
    document.addEventListener("demoUpdatesInstalled",paintCardStatuses);
    setInterval(()=>{if(selectedProfile()&&page==="index"){text("cpu",sample(12,8)+"%");text("temperature",temp());}},3000);
    initLanguage().then(render).catch(()=>render());
})();
