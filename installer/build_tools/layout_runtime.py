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
    (core/'manager_cards.py').rename(api/'card_management/manager_cards.py')
    (core/'api_server.py').rename(api/'http_server/routes.py')
    server = api/'http_server/routes.py'
    server.write_text(server.read_text().replace('import manager_cards\n','from card_management import manager_cards\n').replace('Path(__file__).with_name("build_info.json")',
                                                'manager_cards.portable.release_file(manager_cards.ROOT.parent, "build_info.json")')
                      .replace('Path(__file__).with_name("web")','manager_cards.ROOT / "web"'))
    cards = api/'card_management/manager_cards.py'
    cards.write_text(cards.read_text().replace('ROOT = Path(__file__).resolve().parent',
                                               'from runtime_paths import CORE as ROOT'))
    source=cards.read_text()
    source=source.replace('MODE_FILE = STATE.parent / ".server-mode"','MODE_FILE = portable.state_file(STATE.parent,".server-mode")')
    source=source.replace('UNINSTALL_CLIENT = STATE.parent / ".uninstall-client"','UNINSTALL_CLIENT = portable.state_file(STATE.parent,".uninstall-client")')
    source=source.replace('return not MODE_FILE.is_file() or MODE_FILE.read_text() != "offline"',
                          'return portable.server_online(STATE.parent)')
    source=source.replace('                    if body["enabled"]:\n                        if MODE_FILE.exists():\n                            MODE_FILE.unlink()\n                    else:\n                        MODE_FILE.write_text("offline")',
                          '                    portable.set_online(STATE.parent,body["enabled"])')
    source=source.replace('                with LOCK:\n                    portable.set_online(STATE.parent,body["enabled"])',
                          '                set_catalog_mode(body["enabled"])')
    source=source.replace('allowed = json.loads(UNINSTALL_CLIENT.read_text())["address"]',
                          'allowed = portable.read(UNINSTALL_CLIENT)["address"]')
    source=source.replace('except FileNotFoundError:\n        raise PermissionError("uninstall_client_missing")',
                          'except (OSError,ValueError,TypeError,KeyError):\n        raise PermissionError("uninstall_client_missing")')
    cards.write_text(source)
    # Older launchers and diagnostics import api_server from the core directory.
    (core/'api_server.py').write_text('import runtime_paths\nfrom http_server.routes import *\n'
                                     'if __name__ == "__main__":\n    raise SystemExit(main())\n')
    # Diagnostic collection has its own runtime directory; recovery remains opt-in.
    diagnostic = app/'printer_data'
    diagnostic.mkdir()
    (core/'printer_data.py').rename(diagnostic/'printer_data.py')
    (core/'printer_stack_recovery.py').rename(app/'installer/recovery/printer_recovery.py')
    cli = core/'manager_installer_cli.py'
    cli.write_text(cli.read_text().replace('from __future__ import annotations',
                                            'from __future__ import annotations\nimport runtime_paths')
                   .replace('from printer_stack_recovery import','from printer_recovery import'))
    # Preserve the old recovery import for base tooling without duplicating implementation.
    (core/'printer_stack_recovery.py').write_text('import runtime_paths\nfrom printer_recovery import *\n')
    # The collector is independent of root privileges; stack inspection is exposed separately.
    (diagnostic/'printer_stack.py').write_text(
        '"""Factory software inspection; changes require the separate recovery command."""\n'
        'from printer_recovery import check_printer_stack, inspect_factory_archive\n')
    diagnostic_hashes = {path.relative_to(app).as_posix():hashlib.sha256(path.read_bytes()).hexdigest()
                         for path in diagnostic.iterdir() if path.is_file()}
    (core/'printer_data_files.json').write_text(json.dumps(diagnostic_hashes,sort_keys=True,indent=2))
    hashes = {}
    for directory in (api,adapter):
        for path in directory.rglob('*'):
            if path.is_file():
                hashes[path.relative_to(app).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    (core/'runtime_files.json').write_text(json.dumps(hashes,sort_keys=True,indent=2))
    # Keep the older base archive tools, but place installation-specific code in
    # the installer component. Legacy archive validators still validate their
    # original archive format, not a portable development ZIP.
    base_install = (
        'test_install_executor.py','test_install_confirmation.py','test_install_cli.py',
        'terminal_menu.py','install_preflight.py','installer_cli.py','installer_decision.py',
        'installer_lifecycle.py','installer_plan.py','manager_installer_cli.py',
        'bundle_validator.py','compatibility.py','ownership_manifest.py','ownership_manifest_writer.py',
        'manager_backup.py',
    )
    for name in base_install:
        dest=app/'installer/legacy'/name
        (core/name).rename(dest)
        source=dest.read_text()
        if 'import runtime_paths\n' in source:
            source=source.replace('import runtime_paths\n','from legacy_context import runtime_paths\n',1)
        else:
            marker='from __future__ import annotations'
            if marker not in source:
                raise ValueError('Missing base installer import boundary: '+name)
            source=source.replace(marker,marker+'\nfrom legacy_context import runtime_paths',1)
        # Shared metadata remains in core until its dedicated path migration.
        if name=='installer_decision.py':
            source=source.replace('from legacy_context import runtime_paths','from legacy_context import runtime_paths\nfrom portable import release_file')
            source=source.replace('Path(__file__).with_name("build_info.json")','release_file(runtime_paths.APP, "build_info.json")')
        elif name=='install_preflight.py':
            source=source.replace('core_root = Path(__file__).resolve().parent','core_root = runtime_paths.CORE')
        elif name=='installer_lifecycle.py':
            # These are legacy service/proxy templates, still located in core.
            source=source.replace('Path(__file__).with_name("systemd")','(runtime_paths.CORE / "systemd")')
            source=source.replace('Path(__file__).with_name("nginx")','(runtime_paths.CORE / "nginx")')
        compile(source,str(dest),'exec')
        dest.write_text(source)
    (core/'compatibility_matrix.json').rename(app/'installer/legacy/compatibility_matrix.json')
    # The original host report and legacy unit preflight remain core utilities.
    for name in ('host_report.py','service_unit.py'):
        filename=core/name
        source=filename.read_text().replace('from __future__ import annotations',
                                            'from __future__ import annotations\nfrom portable import release_file')
        source=source.replace('Path(__file__).with_name("build_info.json")',
                              'release_file(Path(__file__).resolve().parents[1], "build_info.json")')
        compile(source,str(filename),'exec')
        filename.write_text(source)
    write_service_manifest(app)


def write_service_manifest(app):
    """Refresh after adding immutable installer metadata to a complete kit."""
    core=app/'core'
    # Generated only after the standalone helper and provisioner are embedded.
    service_files = {path.relative_to(app).as_posix():hashlib.sha256(path.read_bytes()).hexdigest()
                     for name in ('installer','uninstaller')
                     for path in (app/name).rglob('*') if path.is_file()}
    (core/'service_files.json').write_text(json.dumps(service_files,sort_keys=True,indent=2))
