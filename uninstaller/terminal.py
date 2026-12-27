"""Unprivileged terminal display for the separate uninstaller."""
import json
from pathlib import Path
import subprocess
import sys
import time

def language(root):
    path=root/'data/installer/terminal_language.json'
    try:
        if sys.stdout.isatty() and path.resolve()==path and path.is_file() and path.stat().st_size<=64:
            if json.loads(path.read_text())=='ru':return 'ru'
    except (OSError,ValueError):
        pass
    return 'en'

def run(mask, root=Path('/home/mks/x4-manager'), popen=subprocess.Popen):
    ru=language(root)=='ru'
    start=time.monotonic()
    def say(a,b):
        print('[X4] '+(a if ru else b),flush=True)
    say('Удаление выбранных файлов Manager','Removing selected Manager files')
    process=popen(['sudo','-n','/usr/local/sbin/x4-manager-maintenance','uninstall',str(mask)])
    while True:
        try:
            code=process.wait(timeout=5)
            break
        except subprocess.TimeoutExpired:
            say('Удаление выполняется…','Removal in progress…')
    say('Удаление завершено' if code==0 else 'Удаление не выполнено',
        'Removal completed' if code==0 else 'Removal failed')
    elapsed='%.1f s'%(time.monotonic()-start)
    say('Время выполнения: '+elapsed,'Elapsed: '+elapsed)
    return code
