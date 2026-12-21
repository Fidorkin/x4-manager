"""Normalize former factory folder names in a staged application copy."""
from pathlib import Path
import re

import portable as p
from components import trash_entry


def former_factory_name(uid, name, kind):
    prefix = 'x4.'+kind+'.'
    if not uid.startswith(prefix):
        return name
    short = uid[len(prefix):]
    if kind == 'module' and short in p.FIXED:
        return name
    if name == short.capitalize():
        return short.replace('-', '_')
    return name


def rename_factory_folder(folder, kind):
    manifest = folder/(kind+'.json')
    if not manifest.is_file():
        return folder
    name = former_factory_name(p.read(manifest)['id'],folder.name,kind)
    if name == folder.name:
        return folder
    target = folder.with_name(name)
    if any(entry != folder and entry.name.casefold()==name.casefold() for entry in folder.parent.iterdir()):
        raise FileExistsError(str(target))
    folder.rename(target)
    return target


def normalize_legacy_names(previous, app):
    version = p.read(p.release_file(previous,'build_info.json'))['installer_version']
    match = re.match(r'^(\d+)\.(\d+)\.(\d+)',version)
    if not match or tuple(map(int,match.groups())) >= (0,19,4):
        return
    parents = [p.fixed_page(app,'home')]
    for folder in p.movable_entries(app):
        if folder.is_dir() and not folder.name.startswith('.'):
            parents.append(rename_factory_folder(folder,'module'))
    for parent in parents:
        for folder in list(parent.iterdir()):
            if folder.is_dir() and not folder.name.startswith('.') and not p.module_files(folder):
                rename_factory_folder(folder,'extension')
    for folder in p.storage(app,'trash').iterdir():
        try:
            root,receipt,source,name = trash_entry(app,folder.name)
            new_name = former_factory_name(p.read(source/'extension.json')['id'],name,'extension')
        except p.ERRORS:
            # Preserve invalid receipts for the existing diagnostics and recovery process.
            continue
        if name != new_name:
            receipt['path'] = str(Path(receipt['path']).with_name(new_name))
            p.write(root/'receipt.json',receipt)
