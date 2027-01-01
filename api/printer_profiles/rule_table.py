"""Read and validate a data-only identification table. No dynamic code or filesystem probes."""
import json
import math
import re
from pathlib import Path

MODELS = ('x4-pro', 'x4-plus')
FIELDS = ('board', 'klipper', 'kinematics', 'architecture', 'z_max')
MODES = ('required', 'additional', 'ignore')
UID = 'x4.printer-detection'
MAX_BYTES = 16384


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def validate(table):
    if (not isinstance(table, dict) or set(table) != {'schema', 'models'}
            or type(table['schema']) is not int or table['schema'] != 1
            or not isinstance(table['models'], dict) or set(table['models']) != set(MODELS)):
        raise ValueError('invalid_detection_table')
    for rules in table['models'].values():
        if not isinstance(rules, list) or len(rules) != len(FIELDS):
            raise ValueError('invalid_detection_rules')
        seen = set()
        for rule in rules:
            if (not isinstance(rule, dict) or set(rule) != {'id', 'mode', 'value'}
                    or rule['id'] not in FIELDS or rule['id'] in seen or rule['mode'] not in MODES):
                raise ValueError('invalid_detection_rule')
            seen.add(rule['id'])
            value = rule['value']
            if rule['id'] == 'z_max':
                if (not isinstance(value, dict) or set(value) != {'min', 'max', 'exclusive_min'}
                        or not number(value['min']) or not number(value['max'])
                        or not 0 < value['min'] < value['max'] <= 2000
                        or type(value['exclusive_min']) is not bool):
                    raise ValueError('invalid_z_range')
            elif not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 _.-]{0,99}', value):
                raise ValueError('invalid_detection_value')
        if not any(r['mode'] == 'required' for r in rules):
            raise ValueError('required_detection_rule_missing')
    return table


def read(folder):
    folder = Path(folder)
    path = folder / 'table.json'
    if folder.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError('invalid_detection_path')
    with path.open('rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('detection_table_too_large')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('duplicate_detection_key')
            result[key] = value
        return result
    return validate(json.loads(raw.decode('utf-8'), object_pairs_hook=unique))
