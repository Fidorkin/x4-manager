"""Plan a selected factory operation without automatically replacing unrelated packages."""
from installer.verification import manifest as m
from installer.verification.maintenance_inventory import installed, report


def select(root,catalog,requested):
    if (not isinstance(requested,list) or not requested or len(requested)>256
            or any(not isinstance(uid,str) or not m.ID.fullmatch(uid) for uid in requested)
            or len(set(requested))!=len(requested)):
        raise ValueError('invalid_selection')
    previous,old=installed(root)
    if previous is None:raise ValueError('installed_receipt_required')
    rows=m.validate(catalog)
    if 'x4.module.macros' in old and 'x4.module.klipper-config' in rows:
        raise ValueError('helper_upgrade_requires_putty')
    observed={r['id']:r for r in report(root,catalog,verify=True,online=True)}
    chosen=set()
    def add(uid):
        if uid in chosen:return
        r=observed.get(uid)
        if uid not in rows or not r or not r['enabled'] or r['state'] not in ('update','repair','missing'):
            raise ValueError('selection_unavailable')
        chosen.add(uid)
    for uid in requested:add(uid)
    changed=True
    while changed:
        before=set(chosen)
        for uid in list(chosen):
            for dep,version in rows[uid]['requires'].items():
                r=observed.get(dep)
                if not r or not r['enabled']:raise ValueError('dependency_unavailable')
                if r['installed']!=version or r['integrity'] is False:
                    add(dep)
            # build_info belongs to the installer; never lie about core/API versions.
            if uid in ('x4.core','x4.api') and observed[uid]['installed']!=rows[uid]['version']:
                add('x4.installer')
            if uid in ('x4.core','x4.api','x4.installer') and 'x4.printer-detection' in rows and observed['x4.printer-detection']['installed'] is None:
                add('x4.printer-detection')
            if uid=='x4.installer':
                for dep in ('x4.core','x4.api'):
                    if observed[dep]['installed']!=rows[dep]['version']:add(dep)
        # Reverse dependencies of active components must remain compatible.
        versions={uid:(rows[uid]['version'] if uid in chosen else r['installed']) for uid,r in observed.items()}
        for uid,r in observed.items():
            prior=old.get(uid)
            if uid in chosen or not r['enabled'] or not prior:continue
            bad=[dep for dep,v in prior['requires'].items() if versions.get(dep)!=v]
            if not bad:continue
            candidate=rows.get(uid)
            if (candidate and candidate['files']==prior['files'] and candidate['version']==prior['version']
                    and all(versions.get(dep)==v for dep,v in candidate['requires'].items())):
                continue
            add(uid)
        changed=before!=chosen
    versions={uid:(rows[uid]['version'] if uid in chosen else r['installed']) for uid,r in observed.items()}
    for uid in chosen:
        if any(versions.get(dep)!=version for dep,version in rows[uid]['requires'].items()):
            raise ValueError('dependency_unavailable')
    order=[];seen=set()
    def visit(uid):
        if uid in seen:return
        seen.add(uid)
        for dep in rows[uid]['requires']:
            if dep in chosen:visit(dep)
        order.append(uid)
    for uid in sorted(chosen):visit(uid)
    # Refresh the compatibility metadata of byte-identical packages, but no file replacement.
    aliases=[uid for uid,prior in old.items() if uid not in chosen and uid in rows and
             observed.get(uid,{}).get('enabled') and rows[uid]['files']==prior['files'] and
             rows[uid]['version']==prior['version'] and
             all(versions.get(dep)==v for dep,v in rows[uid]['requires'].items())]
    return order,aliases,previous
