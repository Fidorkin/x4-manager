"""Prepare a table-only release on the checked-out main branch (no network access)."""
import argparse
import copy
import json
from pathlib import Path
from api.printer_profiles.rule_table import read, validate, UID
from installer.verification import manifest as m
from installer.build_tools.release_builder import packed

ROOT = Path(__file__).resolve().parents[2]


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode()


def bump(version):
    major, minor, patch, _, _ = m.version_key(version)
    return '{}.{}.{}-dev'.format(major, minor, patch + 1)


def publish(root, table, expected_version):
    """Only the new table ZIP and its release catalog record may change."""
    validate(table)
    folder = root / 'printer_detection'
    releases = root / 'releases'
    current = releases / 'current_v2.json'
    previous_raw = current.read_bytes()
    old = m.parse(previous_raw)
    rows = m.validate(old)
    prior = rows[UID]
    meta = json.loads((folder / 'printer_detection.json').read_text())
    if prior['version'] != expected_version or meta != {'id':UID,'version':expected_version}:
        raise ValueError('detection_revision_conflict')
    for name, digest in prior['files'].items():
        if m.digest((folder / name).read_bytes()) != digest:
            raise ValueError('source_table_mismatch')
    if table == read(folder):
        raise ValueError('detection_no_changes')
    version = bump(expected_version)
    history = json.loads((folder / 'history.json').read_text())
    history.insert(0, {'version':version,'notes':{'ru':'Обновлены параметры определения принтера.','en':'Updated printer identification criteria.'}})
    values = {'table.json':encoded(table), 'printer_detection.json':encoded({'id':UID,'version':version}),
              'history.json':encoded(history)}
    new = copy.deepcopy(old)
    new['release'] = bump(old['release'])
    archive = packed(releases / 'packages', UID, version, values)
    replacement = dict(archive,root=prior['root'],requires=prior['requires'])
    new['components'] = [replacement if r['id']==UID else r for r in new['components']]
    m.validate(new)
    updated = encoded(new)
    if (releases / 'history' / (new['release']+'.json')).exists():
        raise ValueError('release_already_exists')
    for name, raw in values.items():
        (folder / name).write_bytes(raw)
    (releases / 'previous.json').write_bytes(previous_raw)
    (releases / 'history' / (new['release']+'.json')).write_bytes(updated)
    current.write_bytes(updated)
    return version


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('table', type=Path)
    parser.add_argument('expected_version')
    args = parser.parse_args()
    print(publish(ROOT, json.loads(args.table.read_text()), args.expected_version))
