"""Build the root-owned maintenance helper's isolated in-memory modules.

The local HTTP API uses explicit packages. The privileged helper retains its
flat, private module namespace and never imports files from the writable app.
Only the fixed embedded source set is translated, at build time.
"""
import re

MODULES = (
    ('installer/update', 'emmc_catalog'),
    ('api/printer_profiles', 'detection'),
    ('api/emmc/cleanup', 'emmc_cleanup'), ('api/emmc/cleanup', 'emmc_executor'),
    ('api/emmc/cleanup', 'apt_cache_policy'),
    ('api/emmc/policy', 'emmc_trust'), ('api/emmc', 'emmc_diagnostics'),
    ('api/emmc/diagnostics', 'storage_health'),
    ('api/emmc/expansion', 'emmc_expansion'), ('api/emmc/expansion', 'emmc_expand_executor'),
    ('api/emmc', 'emmc_capacity'),
    ('api/emmc', 'emmc_privileged'), ('api/operations', 'operation_progress'),
    ('api/rdp', 'rdp_diagnostics'), ('api/rdp', 'rdp_repair'),
    ('api/rdp/packages', 'rdp_packages'), ('api/rdp/packages', 'rdp_repositories'),
)


def sources(app):
    embedded = []
    for path, name in MODULES:
        source = (app / path / (name + '.py')).read_text()
        for directory, module in MODULES:
            if not directory.startswith('api/'):
                continue
            group = re.escape(directory[len('api/'):].replace('/', '.'))
            source = re.sub(r'(?m)^(\s*)from ' + group + r'\.' + module + r' import ',
                            r'\1from ' + module + ' import ', source)
            source = re.sub(r'(?m)^(\s*)from ' + group + ' import ' + module + r'(?=\s|$)',
                            r'\1import ' + module, source)
        compile(source, name + '.py', 'exec')
        embedded.append((name, source))
    return embedded
