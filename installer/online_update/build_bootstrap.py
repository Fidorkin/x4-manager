"""Build a small reproducible executable zipapp; only standard Python is needed."""
from pathlib import Path
import zipfile

ROOT=Path(__file__).resolve().parents[2]
SOURCES=('check_print_state.py','online_update/__init__.py','online_update/manifest.py',
         'online_update/transport.py','online_update/overrides.py','online_update/local_inventory.py','online_update/candidate.py',
         'online_update/operation_state.py','online_update/bootstrap_entry.py')


def build(output):
    with zipfile.ZipFile(str(output),'x') as out:
        def add(name,raw):
            entry=zipfile.ZipInfo(name);entry.external_attr=0o100644<<16
            out.writestr(entry,raw,compress_type=zipfile.ZIP_DEFLATED)
        add('__main__.py',b'from installer.online_update.bootstrap_entry import main\nraise SystemExit(main())\n')
        add('installer/__init__.py',b'')
        for name in SOURCES:add('installer/'+name,(ROOT/'installer'/name).read_bytes())


if __name__=='__main__':
    import sys
    build(Path(sys.argv[1]))
