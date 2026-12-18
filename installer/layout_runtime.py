"""Build the API and offline adapter trees in the unpacked application."""
import hashlib
import json


def build_runtime(app):
    core = app/'core'
    api = app/'api'
    adapter = app/'adapter'
    (core/'adapters').rename(adapter)
    for name in ('adapter_registry.py','adapter_runtime.py'):
        (core/name).rename(adapter/name)
    registry = adapter/'adapter_registry.py'
    registry.write_text(registry.read_text().replace('Path(__file__).with_name("adapters")',
                                                     'Path(__file__).resolve().parent'))
    manifest = adapter/'manifest.json'
    data = json.loads(manifest.read_text())
    for item in data['adapters']:
        old = adapter/item['descriptor']
        stem = old.stem.replace('-', '_')
        if item['kind']=='linux':
            directory = adapter/'linux/Debian'
        else:
            directory = adapter/'printers/Artillery'/stem.upper()
        directory.mkdir(parents=True,exist_ok=True)
        for parent in (directory,directory.parent):
            (parent/'__init__.py').touch()
        old.rename(directory/(stem+'.json'))
        (old.parent/(stem+'.py')).rename(directory/(stem+'.py'))
        item['descriptor'] = (directory/(stem+'.json')).relative_to(adapter).as_posix()
    manifest.write_text(json.dumps(data,indent=2)+'\n')
    for path in list(core.glob('*.py'))+[adapter/'adapter_runtime.py']:
        source = path.read_text()
        updated = source.replace('from adapters.linux.debian_family import',
                                 'from adapter.linux.Debian.debian_family import')
        for model in ('pro','plus'):
            updated = updated.replace('from adapters.printers.x4_'+model+' import',
                'from adapter.printers.Artillery.X4_'+model.upper()+'.x4_'+model+' import')
        updated = updated.replace('from adapter_registry import','from adapter.adapter_registry import')
        updated = updated.replace('from adapter_runtime import','from adapter.adapter_runtime import')
        if updated != source:
            if path.parent==core:
                position = updated.index('from __future__ import annotations') if 'from __future__ import annotations' in updated else -1
                position = updated.index('\n',position)+1 if position>=0 else 0
                updated = updated[:position]+'import runtime_paths\n'+updated[position:]
            path.write_text(updated)
    (core/'manager_cards.py').rename(api/'manager_cards.py')
    (core/'api_server.py').rename(api/'routes.py')
    server = api/'routes.py'
    server.write_text(server.read_text().replace('Path(__file__).with_name("build_info.json")',
                                                'manager_cards.ROOT / "build_info.json"')
                      .replace('Path(__file__).with_name("web")','manager_cards.ROOT / "web"'))
    cards = api/'manager_cards.py'
    cards.write_text(cards.read_text().replace('ROOT = Path(__file__).resolve().parent',
                                               'from runtime_paths import CORE as ROOT'))
    # Older launchers and diagnostics import api_server from the core directory.
    (core/'api_server.py').write_text('import runtime_paths\nfrom routes import *\n'
                                     'if __name__ == "__main__":\n    raise SystemExit(main())\n')
    hashes = {}
    for directory in (api,adapter):
        for path in directory.rglob('*'):
            if path.is_file():
                hashes[path.relative_to(app).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    (core/'runtime_files.json').write_text(json.dumps(hashes,sort_keys=True,indent=2))
