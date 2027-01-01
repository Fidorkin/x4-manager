"""Add the experimental service/API only to a deliberately enabled build.

No change to the bytes of the already published normal kit.
"""
from pathlib import Path
from installer.build_tools.build_worker import archive
from installer.system.root_bridge import PERMISSIONS

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent


def replace_once(text,old,new):
    if text.count(old)!=1:raise ValueError('integration source changed: '+old[:60])
    return text.replace(old,new,1)


def helper_source(helper):
    # Compile a trusted, fixed bridge at installation time. No dynamic module
    # or parameters from a writable Manager folder are passed to root.
    constants='ONLINE_BRIDGE_SOURCE = '+repr((ROOT/'installer/system/root_bridge.py').read_text())+'\n'
    constants+='ONLINE_WORKER_ARCHIVE = '+repr(archive())+'\n'
    constants+='ONLINE_PRINT_SOURCE = '+repr((ROOT/'installer/printer_safety/check_print_state.py').read_text())+'\n'
    start=helper.index('def idle():')
    end=helper.index('\nLEDGER =',start)
    helper=helper[:start]+"def idle():\n    return online_idle()\n\n"+helper[end:]
    source=replace_once(helper,'def main():',constants+'''
def online_idle():
    ns={'__name__':'x4_online_print_guard'}
    exec(compile(ONLINE_PRINT_SOURCE,'check_print_state.py','exec'),ns)
    return ns['require_idle']()

def main():''')
    source=replace_once(source,'    if action == "firewall" and len(sys.argv) == 2:', '''    if action.startswith("online-"):
        bridge=types.ModuleType('x4_online_bridge')
        exec(compile(ONLINE_BRIDGE_SOURCE,'root_bridge.py','exec'),bridge.__dict__)
        return bridge.dispatch(sys.modules[__name__],action,ONLINE_WORKER_ARCHIVE,ONLINE_PRINT_SOURCE)
    if action == "firewall" and len(sys.argv) == 2:''')
    compile(source,'maintenance','exec');return source


def provision_source(source):
    source=replace_once(source,'EMMC_PERMISSION = False','EMMC_PERMISSION = False\nONLINE_PERMISSION = True')
    source=replace_once(source,'capacity=True,emmc_tools=True):','capacity=True,emmc_tools=True,online=None):')
    line="    return ('mks ALL=(root) NOPASSWD: '+', '.join(commands)+'\\n').encode()"
    inserted="    if online is None:online=ONLINE_PERMISSION\n    if online:commands.extend(u.HELPER+' '+name for name in "+repr(PERMISSIONS)+")\n"
    source=replace_once(source,line,inserted+line)
    source=replace_once(source,'check_policy,rdp,rdp_packages,rdp_repositories,capacity,emmc_tools)\n','check_policy,rdp,rdp_packages,rdp_repositories,capacity,emmc_tools,online)\n                               for online in (False,True)\n')
    source=replace_once(source,"        if EMMC_PERMISSION:\n            raise ValueError('Unrecognized Manager sudoers policy')","        if EMMC_PERMISSION or ONLINE_PERMISSION:\n            raise ValueError('Unrecognized Manager sudoers policy')")
    source=source.replace('u.idle()','u.online_idle()')
    source=replace_once(source,"        u.run('systemctl','enable','--now',u.UNIT)","        u.online_idle()\n        u.run('systemctl','enable','--now',u.UNIT)")
    source=replace_once(source,'        u.firewall()\n        u.record()','        u.online_idle()\n        u.firewall()\n        u.online_idle()\n        u.record()')
    source=replace_once(source,"        durable_write(u.LEDGER,new,0o600)\n        u.verify()","        durable_write(u.LEDGER,new,0o600)\n        u.verify()\n        u.online_idle()")
    compile(source,'provision','exec');return source


def startup_source(source):
    return replace_once(source,'from api_server import LOOPBACK, validate_listen_address',
        """# The root-owned helper carries a recovery engine independent of switched code.
if __name__ == '__main__' and sys.argv[1:2] == ['start']:
    journal=Path('/home/mks/x4-manager/.x4-switch.json')
    if journal.exists() or journal.is_symlink():
        subprocess.run(['/usr/bin/python3','-I','-B','/usr/local/sbin/x4-manager-maintenance','online-worker-prestart'],
                       check=True,cwd='/')
from api_server import LOOPBACK, validate_listen_address""")


def api_source(app,source):
    (app/'api/update_recovery/online_updates.py').write_text((ROOT/'installer/update/http_api.py').read_text())
    (app/'api/update_recovery/online_print_state.py').write_text((ROOT/'installer/printer_safety/check_print_state.py').read_text())
    source=replace_once(source,'import manager_cards\n','import manager_cards\nfrom update_recovery import online_updates\nfrom printer_status import observations\n')
    source=replace_once(source,'    def do_GET(self) -> None:\n', '''    def do_GET(self) -> None:
        if urlsplit(self.path).path == '/api/print-state':
            return observations.printing(self)
        if urlsplit(self.path).path == '/api/printer-observation':
            return observations.status(self)
        if urlsplit(self.path).path.startswith('/api/installer/'):
            return online_updates.get(self)
''')
    source=replace_once(source,'    def do_POST(self):\n', '''    def do_POST(self):
        if self.path == '/api/installer/action':
            return online_updates.start(self,manager_cards.check_uninstall_client)
''')
    compile(source,'routes','exec');return source


def clean_source(source):
    source=replace_once(source,'import components as c','import components as c\nfrom installer.printer_safety.check_print_state import require_idle')
    return source.replace('c.idle()','require_idle()')


def removal_source(source):
    start=source.index('def snapshot_backups(root):')
    end=source.index('\ndef remove(root,',start)
    section=source[start:end]
    section=replace_once(section,'    if not any(parent.iterdir()):\n        parent.rmdir()', '''    online=parent/'online'
    if online.exists() or online.is_symlink():
        owned_directory(root,online)
        for path in online.iterdir():
            if re.fullmatch(r'(?:[.]redundant-)?online-backup[.][0-9a-f]{32}',path.name):
                remove_tree(root,path)
        if not any(online.iterdir()):
            online.rmdir()
    if not any(parent.iterdir()):
        parent.rmdir()''')
    return source[:start]+section+source[end:]


def describe_sources(app):
    import json
    path=app/'api/file_catalog/file_catalog_descriptions.json'
    data=json.loads(path.read_text())
    descriptions={
        'bootstrap':('Начальный запуск установщика','Installer bootstrap'),
        'downloader':('Код загрузки архивов','Archive download code'),
        'installation':('Подготовка и установка','Preparation and installation'),
        'verification':('Проверка версий и целостности','Version and integrity checks'),
        'migration':('Перенос прежней структуры и данных','Migration of earlier layout and data'),
        'printer_safety':('Контроль состояния печати','Print safety checks'),
        'build_tools':('Сборка пакетов и загрузчиков','Package and bootstrap build tools'),
        'legacy':('Совместимость с прежними комплектами','Legacy kit compatibility'),
        'check_print_state.py':('Контроль печати через локальный Moonraker','Print-state guard via local Moonraker'),
        'bootstrap_entry.py':('Независимый загрузчик установщика','Independent installer bootstrap'),
        'initial_install.py':('Чистая установка и переход с прежнего помощника','Clean install and legacy helper migration'),
        'prepare_entry.py':('Подготовка проверенного кандидата','Verified candidate preparation'),
        'manifest.py':('Проверка каталога и контрольных сумм компонентов','Component manifest and checksum validation'),
        'release_builder.py':('Сборка каталога независимых пакетов','Independent release package builder'),
        'transport.py':('Безопасная загрузка с контролем печати','Guarded package transfer'),
        'local_inventory.py':('Локальные версии и целостность компонентов','Local component versions and integrity'),
        'candidate.py':('Сборка полного проверенного кандидата','Complete verified candidate assembly'),
        'activation.py':('Транзакционная активация и откат','Transactional activation and rollback'),
        'fs_ops.py':('Безопасные операции файловой системы','Safe filesystem operations'),
        'overrides.py':('Проверенные пользовательские изменения','Verified personal overrides'),
        'preserve.py':('Перенос пользовательских данных по ID','Preserve personal data by ID'),
        'operation_state.py':('Состояние и журнал установщика','Installer status and log'),
        'worker.py':('Независимый фоновый установщик','Independent background installer'),
        'root_bridge.py':('Фиксированные системные команды Manager','Fixed Manager system commands'),
        'service_control.py':('Управление службой и проверка запуска','Service control and health checks'),
        'port_migration.py':('Безопасный перенос порта Manager и собственного правила UFW','Guarded Manager port and owned UFW rule migration'),
        'backup_rotation.py':('Очистка только дубликатов резервных копий','Remove duplicate backups only'),
        'manager_size':('Расчёт размера каталога Manager','Manager workspace size'),
        'manager_size.py':('Подсчёт занятого дискового пространства','Allocated disk usage calculation'),
        'online_updates.py':('Локальный API установщика','Local installer API'),
        'online_print_state.py':('Проверка печати для локального API','Print guard for local API'),
        'update_recovery':('Карточка обновления и восстановления','Update and recovery card'),
        'update_recovery.css':('Стили карточки обновлений','Update card styles'),
        'catalog.json':('Каталог версий и контрольных сумм','Version and checksum catalog'),
        'status.json':('Последнее состояние установщика','Latest installer state'),
        'operations.jsonl':('Журнал операций установщика','Installer operation log'),
        'online':('Резервные снимки онлайн-обновлений','Online update rollback snapshots'),
        '.x4-switch.json':('Журнал транзакции замены и восстановления','Switch and recovery transaction journal'),
    }
    data['names'].update({name:{'ru':ru,'en':en} for name,(ru,en) in descriptions.items()})
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
