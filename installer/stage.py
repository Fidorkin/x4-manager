"""Prepare and validate a separate app directory, leaving the active tree untouched."""
import argparse
import os
from pathlib import Path
import shutil
import sys
import tempfile

sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
from kit_paths import BASE as SOURCE, CORE, UPDATER, require_kit
sys.path.insert(0,str(CORE))
sys.path.insert(0,str(UPDATER))
import portable as p
from components import space,files
from installer.migration.migrate import migrate


def stage(destination,previous=None):
    require_kit()
    if destination.exists() or destination.is_symlink() or SOURCE in destination.resolve().parents:
        raise FileExistsError(str(destination))
    if not (SOURCE/'manager-cards.json').is_file():
        raise ValueError('Run from an unpacked development package')
    space(destination.parent,sum(f.stat().st_size for f in files(SOURCE)))
    base=destination.parent/'temp' if (destination.parent/'temp').is_dir() and SOURCE.parent==destination.parent/'temp' else destination.parent
    with tempfile.TemporaryDirectory(dir=str(base)) as tmp:
        target=Path(tmp)/'app'
        shutil.copytree(str(SOURCE),str(target),ignore=shutil.ignore_patterns('__pycache__'))
        for name in ('data','backups','temp','logs','trash'):
            (target/name).mkdir(exist_ok=True)
        for manifest in target.rglob('extension.json'):
            (manifest.parent/'data').mkdir(exist_ok=True)
        if previous is not None:
            migrate(previous,target)
        if p.scan(target)[3]:
            raise ValueError('Invalid component registry')
        for path in ('printer_data/printer_data.py','printer_data/printer_stack.py','installer/recovery/printer_recovery.py',
                 'api/start_HTTP_server.py','api/http_server/routes.py','adapter/adapter_runtime.py',
                 'installer/legacy/legacy_context.py','installer/legacy/installer_decision.py',
                 'installer/legacy/compatibility.py','installer/legacy/manager_installer_cli.py',
                 'adapter/adapter_registry.py','core/runtime_paths.py','core/api_server.py','api/card_management/manager_cards.py',
                     'core/portable.py','api/component_controls/controls.py','core/render_interface.py'):
            compile((target/path).read_text(),path,'exec')
        if not (target/'core/web/app.css').is_file():
            raise ValueError('Missing stylesheet')
        if not (target/'core/web/index.html').is_file() or not (target/'core/web/app.js').is_file():
            raise ValueError('Missing interface')
        target.rename(destination)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('destination',type=Path)
    parser.add_argument('--from-tree',type=Path)
    opt=parser.parse_args()
    stage(opt.destination.absolute(),opt.from_tree)
