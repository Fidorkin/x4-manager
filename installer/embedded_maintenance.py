"""Build the root-owned maintenance helper's isolated in-memory modules.

The local HTTP API uses explicit packages. The privileged helper retains its
flat, private module namespace and never imports files from the writable app.
Only the fixed embedded source set is translated, at build time.
"""
import re

MODULES = (
    ('updater', 'emmc_catalog'),
    ('api/emmc', 'emmc_cleanup'), ('api/emmc', 'emmc_executor'),
    ('api/emmc', 'emmc_trust'), ('api/emmc', 'emmc_diagnostics'),
    ('api/emmc', 'emmc_expansion'), ('api/emmc', 'emmc_expand_executor'),
    ('api/emmc', 'emmc_privileged'), ('api/operations', 'operation_progress'),
    ('api/rdp', 'rdp_diagnostics'), ('api/rdp', 'rdp_repair'),
    ('api/rdp', 'rdp_packages'), ('api/rdp', 'rdp_repositories'),
)


def sources(app):
    embedded = []
    for path, name in MODULES:
        source = (app / path / (name + '.py')).read_text()
        for directory, module in MODULES:
            if not directory.startswith('api/'):
                continue
            group = directory.split('/')[-1]
            source = re.sub(r'(?m)^(\s*)from ' + group + r'\.' + module + r' import ',
                            r'\1from ' + module + ' import ', source)
            source = re.sub(r'(?m)^(\s*)from ' + group + ' import ' + module + r'(?=\s|$)',
                            r'\1import ' + module, source)
        compile(source, name + '.py', 'exec')
        embedded.append((name, source))
    return embedded
