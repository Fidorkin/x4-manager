"""Build the development tree in a NEW destination, without touching host services."""
import ast
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import runpy
import shutil
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT / 'core'))
import portable as registry
from installer.build_tools import printer_selection_assets
sys.path.insert(0,str(ROOT/'installer'))

PIN = '17e1047df8b83d950552cdd71731fdd769a7bdd0e134f5aa90c40b8603475a16'
VERSION = '0.59.0-dev'


def unpack(raw):
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        return {f.name:archive.extractfile(f).read() for f in archive if f.isfile()}


def bootstrap(app):
    raw = (ROOT / 'artifacts/x4-manager-install-r3-0.3.0-dev.tar.gz.b64').read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError('bootstrap checksum')
    kit = unpack(base64.b64decode(raw))
    files = kit
    for _ in range(2):
        files = unpack(next(v for k,v in files.items() if k.endswith('.tar.gz')))
    for name,value in files.items():
        relative = Path(name.split('/',1)[1])
        if relative.parts[0] == 'core' and '..' not in relative.parts:
            path = app / relative
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(value)
    with tempfile.TemporaryDirectory() as work:
        for name in ['manager_cards.py','manager_cards.js']:
            (Path(work) / name).write_bytes(kit[name])
        original = runpy.run_path(str(Path(work) / 'manager_cards.py'))
        original['install_runtime'](app,json.loads(kit['kit.json']))
    return original


def prepare_sources(app):
    # One-time extraction of editable factory folders for the repository.
    core = app / 'core'
    js = (core / 'web/app.js').read_text()
    translations = json.loads(re.search('var translations = (.*);',js)[1])
    (core / 'languages').mkdir()
    identities = {}
    for key in registry.FIXED + registry.STANDARD:
        dest = core / 'modules' / (key.title() if key in registry.FIXED else key)
        version = re.search(r'\b'+key+r': "([0-9.]+)"', js[js.index('var moduleVersions'):])[1]
        registry.init(dest,'module','x4.module.'+key,version,{k:v.pop(key) for k,v in translations.items()})
        old = app / 'modules' / key
        if not old.exists():
            continue
        for folder in old.iterdir():
            code = folder.name
            short = code.split('-',1)[1]
            target = dest / short.replace('-', '_')
            folder.rename(target)
            (target / 'locales').rename(target / 'languages')
            record = registry.read(target / 'extension.json')
            record['id'] = 'x4.extension.' + short
            identities[record['id']] = code
            registry.write(target / 'extension.json',record)
            registry.write(target / 'history.json',[{'version':record['version'],'notes':{'ru':'Перенесено из 0.3.0-dev','en':'Migrated from 0.3.0-dev'}}])
        old.rmdir()
    registry.write(core / 'identities.json',identities)
    for k,v in translations.items():
        registry.write(core / 'languages' / (k+'.json'),v)


def build(dest,previous=None,include_online_engine=True):
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(str(dest))
    with tempfile.TemporaryDirectory(dir=str(dest.parent)) as work:
        app = Path(work) / 'app'
        bootstrap(app)
        core = app / 'core'
        from installer.migration.legacy_factory import snapshot as legacy_snapshot
        legacy_reference=legacy_snapshot(app/'modules')
        shutil.rmtree(str(app / 'modules'))
        for name in ('core/modules','core/languages'):
            shutil.copytree(str(ROOT / name),str(app / name))
        for name in ('identities.json','portable.py','runtime_paths.py','render_interface.py'):
            shutil.copy2(str(ROOT / 'core' / name),str(core / name))
        experimental_card=core/'modules/Settings/update_recovery'
        if include_online_engine:
            identities=core/'identities.json'
            value=registry.read(identities)
            for id in ('update-recovery','trash','user-backups','work-mode','interface-transfer'):value['x4.extension.'+id]='settings-'+id
            registry.write(identities,value)
        else:
            for name in ('update_recovery','trash_card','user_backups','work_mode','interface_transfer'):
                path=core/'modules/Settings'/name
                if path.exists():shutil.rmtree(str(path))
        for name in ('api','installer','uninstaller','printer_detection'):
            patterns=['__pycache__','build.py','package.py','layout_runtime.py','embedded_maintenance.py','build_tools']
            if name=='installer' and not include_online_engine:
                # An explicit minimal build can omit the online engine.
                patterns.extend(('bootstrap','downloader','state','printer_safety','activation.py','fs_ops.py','manifest.py','local_inventory.py','candidate.py','initial_install.py','prepare_entry.py','preserve.py','overrides.py','backup_rotation.py','root_bridge.py','service_control.py','worker.py','http_api.py'))
            shutil.copytree(str(ROOT / name),str(app / name),ignore=shutil.ignore_patterns(*patterns))

        # Pin the known old factory assets from the verified original bootstrap.
        registry.write(app/'installer/migration/legacy_factory.json',legacy_reference)

        # Ship a standalone provisioner, independent of imports from the writable app.
        startup=core/'home_install.py'
        original_startup=startup.read_text()
        tree=ast.parse(original_startup)
        unit=next(ast.literal_eval(stmt.value) for stmt in tree.body if isinstance(stmt,ast.Assign)
                  and isinstance(stmt.targets[0],ast.Name) and stmt.targets[0].id=='SERVICE_UNIT')
        # Pin the LAN port explicitly in the owned unit, including during rollback
        # to a runtime whose previous default was 8088.
        legacy_unit=unit
        unit=unit.replace('home_install.py start\n','home_install.py start --port 8888\n')
        if unit==legacy_unit or hashlib.sha256(unit.encode()).hexdigest()!='5691fa6a980eceb282b00bcfdecc45d5ffa2a77abceaebad1235cde95db416e8':
            raise ValueError('Unexpected Manager service unit')
        original_startup=original_startup.replace(legacy_unit,unit).replace('DEFAULT_PORT = 8088','DEFAULT_PORT = 8888')
        if include_online_engine:
            from installer.build_tools import build_integration
            original_startup=build_integration.startup_source(original_startup)
        startup.write_text(original_startup.replace(
            'script = workspace / APP_DIRECTORY / "core" / "api_server.py"',
            'script = workspace / "api" / "start_HTTP_server.py"\n'
            '    if script.is_symlink() or not script.is_file():\n'
            '        script = workspace / APP_DIRECTORY / "api" / "start_HTTP_server.py"',
        ))
        helper_path=app/'uninstaller/cleanup.py'
        links=(app/'uninstaller/system_links.py').read_text()
        helper=helper_path.read_text().replace('LINKS_SOURCE = None','LINKS_SOURCE = '+repr(links))
        removal=(app/'uninstaller/remove_runtime.py').read_text()
        if include_online_engine:
            removal=build_integration.removal_source(removal)
            (app/'uninstaller/remove_runtime.py').write_text(removal)
        helper=helper.replace('RUNTIME_SOURCE = None','RUNTIME_SOURCE = '+repr(removal))
        from installer.build_tools.embedded_maintenance import sources as maintenance_sources
        emmc_sources=maintenance_sources(app)
        helper=helper.replace('EMMC_SOURCES = None','EMMC_SOURCES = '+repr(emmc_sources))
        if include_online_engine:
            from installer.build_tools import build_integration
            helper=build_integration.helper_source(helper)
        compile(helper,str(helper_path),'exec')
        helper_path.write_text(helper)
        provision=app/'installer/system/provision.py'
        script=provision.read_text()
        if include_online_engine:
            script=build_integration.provision_source(script)
            clean=app/'installer/clean.py'
            clean.write_text(build_integration.clean_source(clean.read_text()))
        script=script.replace('SERVICE_TEXT = None','SERVICE_TEXT = '+repr(unit))
        script=script.replace('HELPER_TEXT = None','HELPER_TEXT = '+repr(helper))
        script=script.replace('PORT_MIGRATION_SOURCE = None','PORT_MIGRATION_SOURCE = '+repr((ROOT/'installer/system/port_migration.py').read_text()))
        # A public key is part of the verified build, never read from a
        # writable installed file when granting privileges.
        trust_tree=ast.parse((app/'api/emmc/policy/emmc_trust.py').read_text())
        trust=next(ast.literal_eval(node.value) for node in trust_tree.body
                   if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name)
                   and node.targets[0].id=='TRUSTED_KEYS')
        if not isinstance(trust,dict) or any(
                not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9._-]{1,80}',key)
                or not isinstance(value,bytes) or not value.startswith(b'-----BEGIN PUBLIC KEY-----')
                or len(value)>8192 for key,value in trust.items()):
            raise ValueError('Invalid embedded eMMC trust keys')
        def trust_value(name):
            return next(ast.literal_eval(node.value) for node in trust_tree.body
                        if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name)
                        and node.targets[0].id==name)
        baseline_key=trust_value('BASELINE_KEY_ID')
        remote_keys=trust_value('REMOTE_KEY_IDS')
        if (baseline_key not in trust or not isinstance(remote_keys,tuple)
                or len(remote_keys)!=len(set(remote_keys))
                or set(trust)!={baseline_key,*remote_keys}
                or baseline_key in remote_keys):
            raise ValueError('Invalid eMMC trust key scope')
        verifier=runpy.run_path(str(app/'installer/update/emmc_catalog.py'))
        baseline=verifier['verify']((app/'api/emmc/policy/emmc_baseline.json').read_bytes(),trust)
        if (baseline['key_id']!=baseline_key or baseline['revision']!=0
                or len(baseline['rules'])!=len(verifier['SAFE_PATHS'])
                or any(verifier['allowed_files'](baseline,version,model)!=verifier['SAFE_PATHS']
                       for version in verifier['VERSIONS'] for model in verifier['MODELS'])):
            raise ValueError('Invalid initial eMMC policy')
        script=script.replace('EMMC_PERMISSION = False','EMMC_PERMISSION = '+repr(bool(trust)))

        compile(script,str(provision),'exec')
        provision.write_text(script)
        for name in ('data','backups','temp','logs','trash'):
            (app / name).mkdir()
        for manifest in app.rglob('extension.json'):
            (manifest.parent / 'data').mkdir(exist_ok=True)
        info = registry.read(core / 'build_info.json')
        info.update(installer_version=VERSION, core_version='0.34.0-dev',api_version='0.40.3-dev',
                    base_core=info['core_version'],base_commit=info.pop('source_commit'))
        info.pop('core_published_on',None)
        registry.write(app / 'installer/build_info.json',info)
        (core / 'build_info.json').unlink()
        css=core/'web/app.css'
        css.write_text(css.read_text()+'\n'+(ROOT/'core/css/card_tabs.css').read_text())
        page = core / 'web/index.html'
        help_text = registry.read(core/'modules/Settings/languages/ru.json')['orderHelp']
        page_source=re.sub(r'(<p [^>]*data-i18n="orderHelp"[^>]*>).*?</p>',
                           lambda m:m[1]+help_text+'</p>',page.read_text())
        # Keep versions immediately below languages and pin removal to the menu bottom.
        marker='        <button class="sidebar-meta version-button"'
        if page_source.count(marker)!=1:
            raise ValueError('Sidebar version anchor changed')
        page_source=page_source.replace(marker,'        <div class="side-divider version-divider"></div>\n'+marker,1)
        marker='        </button>\n      </div>\n    </aside>'
        if page_source.count(marker)!=1:
            raise ValueError('Sidebar end anchor changed')
        page_source=page_source.replace(marker,'''        </button>
        <div class="side-divider version-bottom-divider"></div>
''' + (ROOT/'core/manager_size/footer.html').read_text() + '''      </div>
      <div class="sidebar-uninstall" id="sidebar-uninstall">
        <div class="side-divider uninstall-divider"></div>
      </div>
    </aside>''',1)
        page_source=page_source.replace('<a class="nav-item" href="#settings" data-page="settings">','<div class="nav-module nav-settings"><a class="nav-item" href="#settings" data-page="settings">',1)
        page_source=re.sub(r'(<div class="nav-module nav-settings">.*?</a>)',r'\1</div>',page_source,count=1,flags=re.S)
        page_source=page_source.replace('</div>\n          <article class="module-card-editor"', '<!--module:settings--></div>\n          <article class="module-card-editor"',1)
        if "<!--module:settings-->" not in page_source:
            raise ValueError("Missing Settings catalog anchor")
        page_source=re.sub(r'<article class="card"><div class="card-header"><div><h2 data-i18n="theme">.*?</article>', '', page_source, count=1, flags=re.S)
        page_source, count = re.subn(r'(<div class="card-grid" id="standard-settings">\s*<article class="card card-wide")>', r'\1 data-order-id="settings-layout" data-layout-only>', page_source, count=1)
        if count != 1:
            raise ValueError("Missing Settings layout card anchor")
        workspace = '<main class="workspace" id="workspace">'
        if page_source.count(workspace) != 1:
            raise ValueError("Missing workspace anchor")
        page_source = page_source.replace(workspace, workspace+'\n'+(ROOT/'core/printer_selection/warning.html').read_text(), 1)
        page_source = page_source.replace('/app.js?v=modules1','/app.js?v='+VERSION).replace('/app.css?v=modules1','/app.css?v='+VERSION)
        page.write_text(page_source)
        shell = core / 'web/app.js'
        js = re.sub('var translations = .*;', 'var translations = /*core-labels*/;',shell.read_text(),count=1)
        js = js.replace('порту 8088','порту 8888').replace('port 8088','port 8888')
        js = js.replace('document.documentElement.lang !== "en"','document.documentElement.lang === "ru"')
        js = js.replace('const locale=selected.locales[ru()?"ru":"en"];','const locale=selected.locales[document.documentElement.lang] || selected.locales.en;')
        js = js.replace('ru()?selected.ru:selected.en','locale.title').replace('ru()?selected.description.ru:selected.description.en','locale.description || selected.description.en')
        js = js.replace('translations[activeLanguage].coreVersionTitle + " · " + translations[activeLanguage].versionHistory','translations[activeLanguage].versionHistory')
        js = js.replace(', включая x4-manager-downloads','').replace(', including x4-manager-downloads','')
        js = js.replace('article.card[data-order-id]"), el=>','article.card[data-order-id]:not([data-layout-only])"), el=>')
        js = js.replace('!state.catalog[id]', '!state.catalog[id] && !id.startsWith("local-")')
        js = js.replace('version.addEventListener("click", openVersions);', "")
        js = js.replace("button.disabled=!state.online;", "button.disabled=true;button.textContent=label('Обновление через локальный пакет','Local package required');")
        a=js.index('  var orderViews =')
        b=js.index('  /*extension:development-diagnostic-export*/',a)
        js=js[:a]+(core/'modules/Settings/ordering.js').read_text()+js[b:]
        # Card labels belong to individual components. System polling must not replace them.
        a=js.index('        document.querySelectorAll(".card-version").forEach',js.index('displayValue("history-source-commit"'))
        b=js.index('        updateCardLabels();',a)
        js=js[:a]+js[b:]
        a=js.index('  // Core refreshes system information and version labels')
        b=js.index('  new MutationObserver(paint)',a)
        js=js[:a]+js[b:]
        js=js.replace('      state=result;', '      state=result;\n      document.dispatchEvent(new CustomEvent("x4-components-synced",{detail:result}));')
        js=js.replace('  function routePage() {',"""  document.addEventListener("x4-components-synced",event=>{
    for(const [id,module] of Object.entries(event.detail.modules||{})){
      if(Object.hasOwn(moduleVersions,id))moduleVersions[id]=module.version;
    }
    updatePageTitle();
  });
  function routePage() {""")
        # A confirmed maintenance toggle has already updated the table. Defer
        # only the structural refresh until navigation to a different view.
        js=js.replace('if(id || state)location.reload();','if(id || state){if(!id && window.X4MaintenanceLayoutDirty?.() && location.hash==="#settings")return;location.reload();}')
        # A GET started before a mode change cannot overwrite the confirmed POST.
        def replace_once(old,new):
            nonlocal js
            if js.count(old)!=1:
                raise ValueError('Server-mode interface anchor changed: '+old[:60])
            js=js.replace(old,new,1)
        replace_once('let state, busy=false, serverMode=true;',
                     'let state, busy=false, serverMode=null, modePending=false, modeRecovering=false, modeEpoch=0, syncAgain=false;')
        replace_once('modeButton.textContent=serverMode?"ONLINE":"OFFLINE";',
                     'modeButton.textContent=modePending?"":serverMode===null?"—":serverMode?"ONLINE":"OFFLINE";\n    modeButton.dataset.pending=String(modePending);\n    modeButton.disabled=modePending||modeRecovering||serverMode===null;')
        replace_once('modeButton.className="connection-state";','modeButton.className="connection-state server-mode-switch";')
        replace_once('modeButton.dataset.mode=serverMode?"online":"offline";','modeButton.dataset.mode=serverMode===null?"unknown":serverMode?"online":"offline";')
        replace_once('modeButton.setAttribute("aria-checked",String(serverMode));',
                     'if(serverMode===null)modeButton.removeAttribute("aria-checked"); else modeButton.setAttribute("aria-checked",String(serverMode));\n    modeButton.setAttribute("aria-busy",String(modePending||modeRecovering||serverMode===null));')
        replace_once('modeButton.style.color=serverMode?"var(--accent)":"var(--muted)";','')
        start=js.index('  modeButton.onclick=async()=>{')
        end=js.index('  for(const card of cards.values())',start)
        js=js[:start]+"""  modeButton.onclick=async()=>{
    if(modePending||modeRecovering||serverMode===null)return;
    const enabled=!serverMode;
    const task=x4StartProgress();
    modePending=true;
    modeEpoch++;
    paintMode();
    try{
      const data=await post("server-mode",{enabled});
      if(typeof data.server_enabled!=="boolean")throw Error("Invalid server mode");
      serverMode=data.server_enabled;
    }catch(error){
      modeRecovering=true;
      const message=label("Не удалось изменить режим сервера. Проверяем фактическое состояние.","Could not change server mode. Checking actual state.");
      if(typeof x4ShowWarning==="function")x4ShowWarning(message);else notify(message);
    }finally{
      modePending=false;
      paintMode();
      task.finish();
      sync(null,false);
    }
  };
"""+js[end:]
        replace_once('async function sync(id){\n    if(busy)return;\n    busy=true;',
                     'async function sync(id,foreground=true){\n    if(busy||modePending){if(!id)syncAgain=true;return;}\n    syncAgain=false;\n    busy=true;\n    const epoch=modeEpoch;\n    const task=foreground?x4StartProgress():null;')
        replace_once('const result=await response.json();\n      // Rebuild',
                     'const result=await response.json();\n      task?.step();\n      if(epoch!==modeEpoch||modePending){syncAgain=true;return;}\n      if(typeof result.server_enabled!=="boolean")throw Error("Invalid server mode");\n      serverMode=result.server_enabled;\n      modeRecovering=false;\n      paintMode();\n      // Rebuild')
        replace_once('      serverMode=result.server_enabled!==false;\n      paintMode();\n','')
        replace_once('}finally{busy=false;}\n  }\n  document.querySelectorAll("[data-language]")',
                     '}finally{task?.finish();busy=false;if(epoch===modeEpoch&&modeRecovering){modeRecovering=false;paintMode();}if(syncAgain&&!modePending)sync(null,false);}\n  }\n  document.querySelectorAll("[data-language]")')
        replace_once('if(versions){\n    const remove=make("button","");',
                     'const uninstallFooter=document.getElementById("sidebar-uninstall");\n  if(versions&&uninstallFooter){\n    const remove=make("button","");')
        replace_once('versions.before(remove);','uninstallFooter.append(remove);')
        # Render the removal confirmation with the same core dialog shell as history.
        start=js.index('    remove.onclick=()=>{',js.index('uninstallFooter.append(remove);'))
        end=js.index('\n  }\n  let state',start)
        js=js[:start]+(ROOT/'core/uninstall_dialog.js').read_text().rstrip()+js[end:]
        # Retain layout changes in the current page if browser storage is unavailable.
        replace_once('  function getPreference(key) {\n    try { return localStorage.getItem(key) || defaultPreference(key); }\n    catch (_error) { return defaultPreference(key); }\n  }\n\n  function setPreference(key, value) {\n    try { localStorage.setItem(key, value); }\n    catch (_error) { /* The current session can still use the chosen layout. */ }\n  }', """  const sessionPreferences=new Map();
  function getPreference(key) {
    if(sessionPreferences.has(key))return sessionPreferences.get(key);
    try { return localStorage.getItem(key) || defaultPreference(key); }
    catch (_error) { return defaultPreference(key); }
  }
  function setPreference(key, value) {
    const saved=String(value);
    try { localStorage.setItem(key,saved);sessionPreferences.delete(key); }
    catch (_error) {sessionPreferences.set(key,saved);}
  }""")
        # The card title uses the same persistent collapse action as the arrow.
        replace_once('      header.appendChild(button);', '      header.appendChild(button);\n      var heading = header.querySelector("h2");\n      if (heading) {\n        heading.tabIndex = 0;\n        heading.classList.add("card-title-toggle");\n        heading.setAttribute("role","button");\n        heading.setAttribute("aria-controls",body.id);\n        heading.setAttribute("aria-expanded",button.getAttribute("aria-expanded"));\n        heading.addEventListener("click",function(){if(!button.disabled)button.click();});\n        heading.addEventListener("keydown",function(event){if(event.key==="Enter"||event.key===" "){event.preventDefault();if(!button.disabled)button.click();}});\n        button.addEventListener("click",function(){heading.setAttribute("aria-expanded",button.getAttribute("aria-expanded"));});\n      }')
        js=js.replace('for(const card of cards.values())card.style.display="none";', '// Render local cards immediately; sync updates their data.')
        js=js.replace('      state=result;', '      state=result;\n      if(result.catalog_pending)setTimeout(()=>{if(!document.hidden)sync(null,false);},1000);')
        replace_once('sync();},60000);','sync(null,false);},60000);')
        replace_once('function refreshSystem() {','function refreshSystem(foreground=true) {\n    const task=foreground?x4StartProgress():null;')
        replace_once('setConnection(false);\n      });','setConnection(false);\n      }).finally(()=>task?.finish());')
        replace_once('window.setInterval(refreshSystem, 30000);','window.setInterval(()=>refreshSystem(false), 30000);')
        js=js.replace('!state.catalog[id] && !id.startsWith("local-")','!state.catalog[id] && !id.startsWith("local-") && selected.local_only!==true')
        js=js.replace('document.getElementById("settings-theme-button").addEventListener', 'document.getElementById("settings-theme-button")?.addEventListener')
        js=js.replace("var edit = document.querySelector('.module-card-edit[aria-expanded=\"true\"]');", 'var destination = selectedOrderView;')
        js=js.replace('if (shell.classList.contains("phone-layout")) document.getElementById("menu-button").focus();\n    else edit?.focus();', 'if(destination) location.hash="#"+destination;')
        js=js.replace('cards.get(key)?.closest("[data-view]")?.dataset.view!==item.module', '(cards.get(key)?.dataset.originView||cards.get(key)?.closest("[data-view]")?.dataset.view)!==item.module')
        if include_online_engine:
            start=js.index('      controls.replaceChildren(make("h2",label("Расширения"')
            end=js.index('    }catch{',start)
            js=js[:start]+js[end:]
            js=js.replace('settings.append(controls);','')
        shell.write_text((ROOT/'core/global_progress/global_progress.js').read_text()+'\n'+(ROOT/'core/operation_ui.js').read_text()+'\n'+js+'\n'+(ROOT / 'core/history.js').read_text()+(core / 'modules/Settings/favorites.js').read_text()+('' if include_online_engine else ''.join((core/'modules/Settings'/name).read_text() for name in ('preferences.js','components.js','releases.js','user_backups.js')))+'\n'+printer_selection_assets.javascript(ROOT)+'\n'+(ROOT/'core/printer_status/client.js').read_text()+'\n'+(ROOT/'core/manager_size/client.js').read_text()+'\n'+(ROOT/'core/component_layout/client.js').read_text()+'\n/*standalone-extensions*/')
        css = core / 'web/app.css'
        style=css.read_text()
        style=style.replace('.sidebar-bottom .language-divider { margin: 8px 2px; }',
                            '.sidebar-bottom .side-divider, .sidebar-uninstall .side-divider { margin: 8px 2px; }')
        style=style.replace('.sidebar-bottom .manager-uninstall{cursor:pointer}',
                            '.sidebar-bottom {flex-shrink:0}\n'
                            '.sidebar-uninstall {margin-top:auto;flex-shrink:0}\n'
                            '.sidebar-uninstall .manager-uninstall {cursor:pointer;justify-content:center;text-align:center;width:fit-content;max-width:100%;margin-inline:auto}')
        css.write_text(style+'\n'+(core/'modules/Settings/components.css').read_text()+'\n'+(ROOT/'core/server_mode.css').read_text()+'\n'+printer_selection_assets.css(ROOT)+'\n'+(ROOT/'core/rdp.css').read_text()+'\n'+(ROOT/'core/uninstall_dialog.css').read_text()+'\n'+(ROOT/'core/operation_ui.css').read_text()+'\n'+(ROOT/'core/css/global_progress.css').read_text()+'\n'+(ROOT/'core/css/settings_layout.css').read_text()+'\n'+(ROOT/'core/css/printer_status.css').read_text()+'\n'+(ROOT/'core/css/manager_size.css').read_text())
        server = core / 'api_server.py'
        api = server.read_text().replace('256 * 1024','2 * 1024 * 1024').replace('import manager_cards','import manager_cards\nfrom component_controls import controls\nfrom printer_profiles import printer_selection\nfrom file_catalog import file_catalog\nfrom manager_size import manager_size\nimport threading')
        api = api.replace('from manager_size import manager_size', 'from manager_size import manager_size\nfrom emmc.emmc_capacity import summary as emmc_capacity_summary')
        capacity_anchor = '"backing_device_confirmed": False,'
        if api.count(capacity_anchor) != 1:
            raise ValueError('Missing root capacity anchor')
        api = api.replace(capacity_anchor, '**emmc_capacity_summary(total_bytes),')
        api = api.replace('    def do_POST(self):','''    def do_POST(self):
        if self.path == '/api/printer-model':
            return printer_selection.handle(self,manager_cards.LOCK,save=True)
        if self.path == '/api/components':
            return controls.handle(self,manager_cards.check_uninstall_client,manager_cards.LOCK)''')
        api = api.replace('    def do_GET(self) -> None:',"""    def do_GET(self) -> None:
        if urlsplit(self.path).path == '/api/manager-size':
            return manager_size.handle(self)
        if urlsplit(self.path).path == '/api/file-catalog':
            return file_catalog.handle(self,urlsplit(self.path).query)
        if self.path == '/api/printer-model':
            return printer_selection.handle(self,manager_cards.LOCK)
""",1)
        api = api.replace('def main() -> int:', 'def main() -> int:\n    threading.Thread(target=controls.maintenance,daemon=True).start()')
        if include_online_engine:
            api=build_integration.api_source(app,api)
            build_integration.describe_sources(app)
        compile(api,str(server),'exec')
        server.write_text(api)
        runtime = core / 'manager_cards.py'
        source = runtime.read_text().replace('("items", "issues")','("items", "issues", "modules")')
        source = source.replace('if install or time.monotonic()', 'if time.monotonic()')
        source = source[:source.index('# Physical parent selects')]+source[source.index('def catalog_state('):source.index('def folders(')]+'''import portable
import render_interface

def installed_state(path):
    data = read_json(path)
    modules, items, _, issues = portable.snapshot(path.parent, BUILTIN_HASHES)
    return dict(data,items=items,issues=issues,modules=modules)

'''+source[source.index('def web_asset('):]
        source = source[:source.index('def web_asset(')]+'''def web_asset(path):
    with LOCK:
        return render_interface.render(path, BUILTIN_HASHES)


'''+source[source.index('def sync('):]
        source = source.replace('if key not in state["catalog"] or not view:', 'if (key not in state["catalog"] and not key.startswith("local-")) or not view:')
        source = source.replace('state = installed_state(STATE)\n        if not server_enabled()', 'state = installed_state(STATE)\n        if install: raise PermissionError("use_portable_updater")\n        if not server_enabled()')
        source = source.replace('            if install:\n                raise PermissionError("server_disabled")\n','')
        start = source.index('        if install:\n            key = install')
        source = source[:start]+source[source.index('        return dict(state, online=True',start):]
        # Never hold the rendering lock while contacting the remote catalog.
        start=source.index('def sync(')
        end=source.index('\ndef service(',start)
        source=source[:start]+(ROOT/'core/catalog_background.py').read_text()+'\n'+source[end:]
        source = source[:source.index('def install_runtime(')]+source[source.index('BUILTIN_HASHES = {'):source.index('\nRELEASE_DESIGN = ')]
        source = source[:source.index('MAINTENANCE_HELPER = ')]+source[source.index('MAINTENANCE_BIN = '):]
        source = source[:source.index('def configure_maintenance(')]+source[source.index('def maintenance_challenge('):]
        # Re-pin the immutable factory renderers from this verified source tree,
        # before any previous installation is migrated. Never pin user assets.
        tree=ast.parse(source)
        assignment=next(node for node in tree.body if isinstance(node,ast.Assign)
                        and any(isinstance(target,ast.Name) and target.id=='BUILTIN_HASHES'
                                for target in node.targets))
        previous_hashes=ast.literal_eval(assignment.value)
        previous_hashes['equipment-emmc']={k:v for k,v in previous_hashes['equipment-emmc'].items() if k!='style.css'}
        for name in ('partition/client.js','cleanup/client.js','diagnostics/client.js','css/emmc.css'):
            previous_hashes['equipment-emmc'][name]=None
        for model in ('x4-pro','x4-plus','m1-pro'):
            previous_hashes['macros-'+model]={'card.html':None}
        previous_hashes['macros-klipper-config']={'card.html':None,'init.js':None}
        previous_hashes['macros-klipper-config-backup']={'card.html':None,'init.js':None}
        previous_hashes['settings-file-catalog']={'card.html':None,'init.js':None,'css/file_catalog.css':None}
        if include_online_engine:
            previous_hashes['settings-update-recovery']={'card.html':None,'init.js':None,'css/update_recovery.css':None}
            for id in ('trash','user-backups','work-mode','interface-transfer'):previous_hashes['settings-'+id]={'card.html':None,'init.js':None}
        _,items,paths,issues=registry.scan(app,include_inactive=True)
        if issues:
            raise ValueError('invalid factory tree')
        updated={}
        for code,files in previous_hashes.items():
            if code not in items:
                if code not in ('home-putty','home-about','home-system'):
                    raise ValueError('missing factory renderer: '+code)
                updated[code]=files
                continue
            folder=paths[items[code]['permanent_id']]
            updated[code]={}
            for name in files:
                asset=folder/name
                if asset.is_symlink() or not asset.is_file():
                    raise ValueError('missing factory renderer: '+str(asset))
                updated[code][name]=hashlib.sha256(asset.read_bytes()).hexdigest()
        lines=source.splitlines(keepends=True)
        # Python 3.7 lacks end_lineno, so use the next top-level statement.
        following=tree.body[tree.body.index(assignment)+1:]
        suffix=''.join(lines[following[0].lineno-1:]) if following else ''
        source=''.join(lines[:assignment.lineno-1])+'BUILTIN_HASHES = '+repr(updated)+'\n\n'+suffix
        source=source.replace('"install", "repair-rdp", "uninstall"', '"install", "uninstall"')
        compile(source,str(runtime),'exec')
        runtime.write_text(source)
        from installer.build_tools.layout_runtime import build_runtime
        build_runtime(app)
        (app / '.server-mode').write_text('offline')
        if previous is not None:
            sys.path.insert(0,str(ROOT/'installer'))
            from installer.migration.migrate import migrate
            migrate(previous,app)
        if registry.scan(app)[3]:
            raise ValueError('invalid component tree')
        app.rename(dest)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('destination',type=Path)
    parser.add_argument('--from-tree',type=Path)
    args = parser.parse_args()
    build(args.destination.absolute(),args.from_tree)

