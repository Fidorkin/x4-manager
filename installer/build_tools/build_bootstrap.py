"""Build a small reproducible executable zipapp; only standard Python is needed."""
from pathlib import Path
import zipfile
import base64
import hashlib

ROOT=Path(__file__).resolve().parents[2]
SOURCES=('printer_safety/check_print_state.py','verification/manifest.py',
         'downloader/transport.py','migration/overrides.py','verification/local_inventory.py','installation/candidate.py',
         'state/operation_state.py','progress/events.py','progress/terminal.py','progress/status.py',
         'progress/languages/en.json','progress/languages/ru.json','system/service_control.py','bootstrap/bootstrap_entry.py')


def build(output):
    with zipfile.ZipFile(str(output),'x') as out:
        def add(name,raw):
            entry=zipfile.ZipInfo(name);entry.external_attr=0o100644<<16
            out.writestr(entry,raw,compress_type=zipfile.ZIP_DEFLATED)
        add('__main__.py',b'from installer.bootstrap.bootstrap_entry import main\nraise SystemExit(main())\n')
        add('installer/__init__.py',b'')
        for folder in sorted({str(Path(name).parent) for name in SOURCES}):
            add('installer/'+folder+'/__init__.py',b'')
        for name in SOURCES:add('installer/'+name,(ROOT/'installer'/name).read_bytes())


def launcher(archive,output):
    """Embed the small bootstrap in the single HTTPS launcher; no second download."""
    raw=Path(archive).read_bytes()
    encoded=base64.b64encode(raw).decode('ascii')
    digest=hashlib.sha256(raw).hexdigest()
    script="""#!/bin/bash
set -eu
[ "$(id -un)" = mks ] || { echo 'Run as mks (without sudo)' >&2; exit 2; }
work=$(mktemp -d "$HOME/.x4-bootstrap.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
base64 -d > "$work/bootstrap.pyz" <<'X4_BOOTSTRAP'
"""+encoded+"""
X4_BOOTSTRAP
printf '%s  %s\n' '"""+digest+"""' "$work/bootstrap.pyz" | sha256sum --quiet -c -
/usr/bin/python3 -I -B "$work/bootstrap.pyz" "$@"
"""
    with Path(output).open('x') as out:out.write(script)


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('archive',type=Path);parser.add_argument('--launcher',type=Path)
    opt=parser.parse_args();build(opt.archive)
    if opt.launcher:launcher(opt.archive,opt.launcher)
