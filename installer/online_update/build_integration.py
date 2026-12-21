"""Add the experimental service/API only to a deliberately enabled build.

No change to the bytes of the already published normal kit.
"""
from pathlib import Path
from .build_worker import archive
from .root_bridge import PERMISSIONS

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).resolve().parent


def replace_once(text,old,new):
    if text.count(old)!=1:raise ValueError('integration source changed: '+old[:60])
    return text.replace(old,new,1)


def helper_source(helper):
    # Compile a trusted, fixed bridge at installation time. No dynamic module
    # or parameters from a writable Manager folder are passed to root.
    constants='ONLINE_BRIDGE_SOURCE = '+repr((HERE/'root_bridge.py').read_text())+'\n'
    constants+='ONLINE_WORKER_ARCHIVE = '+repr(archive())+'\n'
    constants+='ONLINE_PRINT_SOURCE = '+repr((ROOT/'installer/check_print_state.py').read_text())+'\n'
    source=replace_once(helper,'def main():',constants+'\ndef main():')
    source=replace_once(source,'    if action == "firewall" and len(sys.argv) == 2:', '''    if action.startswith("online-"):
        bridge=types.ModuleType('x4_online_bridge')
        exec(compile(ONLINE_BRIDGE_SOURCE,'root_bridge.py','exec'),bridge.__dict__)
        return bridge.dispatch(sys.modules[__name__],action,ONLINE_WORKER_ARCHIVE,ONLINE_PRINT_SOURCE)
    if action == "firewall" and len(sys.argv) == 2:''')
    compile(source,'maintenance','exec');return source


def provision_source(source):
    source=replace_once(source,'EMMC_PERMISSION = False','EMMC_PERMISSION = False\nONLINE_PERMISSION = True')
    source=replace_once(source,'rdp_repositories=True):','rdp_repositories=True,online=None):')
    line="    return ('mks ALL=(root) NOPASSWD: '+', '.join(commands)+'\\n').encode()"
    inserted="    if online is None:online=ONLINE_PERMISSION\n    if online:commands.extend(u.HELPER+' '+name for name in "+repr(PERMISSIONS)+")\n"
    source=replace_once(source,line,inserted+line)
    source=replace_once(source,'check_policy,rdp,rdp_packages,rdp_repositories)\n','check_policy,rdp,rdp_packages,rdp_repositories,online)\n                               for online in (False,True)\n')
    source=replace_once(source,"        if EMMC_PERMISSION:\n            raise ValueError('Unrecognized Manager sudoers policy')","        if EMMC_PERMISSION or ONLINE_PERMISSION:\n            raise ValueError('Unrecognized Manager sudoers policy')")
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
    (app/'api/online_updates.py').write_text((HERE/'http_api.py').read_text())
    (app/'api/online_print_state.py').write_text((ROOT/'installer/check_print_state.py').read_text())
    source=replace_once(source,'import manager_cards\n','import manager_cards\nimport online_updates\n')
    source=replace_once(source,'    def do_GET(self) -> None:\n', '''    def do_GET(self) -> None:
        if urlsplit(self.path).path.startswith('/api/installer/'):
            return online_updates.get(self)
''')
    source=replace_once(source,'    def do_POST(self):\n', '''    def do_POST(self):
        if self.path == '/api/installer/action':
            return online_updates.start(self,manager_cards.check_uninstall_client)
''')
    compile(source,'routes','exec');return source
