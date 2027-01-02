"""Compare read-only observations to validated, separately updatable identification rules."""
import re
from pathlib import Path
from .detection import x4_model
from .rule_table import read, validate, number, MODELS, RANGES


def normalize(value):
    return re.sub(r'[\s_-]+', ' ', value.strip().lower())


def comparison(rule, actual):
    expected = rule['value']
    if rule['id'] in RANGES:
        lo, hi = expected['min'], expected['max']
        display = ('>' if expected['exclusive_min'] else '') + str(lo) + '–' + str(hi)
        matched = number(actual) and (actual > lo if expected['exclusive_min'] else actual >= lo) and actual <= hi
        status = 'unknown' if not number(actual) else 'match' if matched else 'mismatch'
    else:
        display = expected
        status = 'unknown' if not isinstance(actual, str) or not actual else 'match' if normalize(actual) == normalize(expected) else 'mismatch'
    return dict(id=rule['id'], mode=rule['mode'], actual=actual, expected=display, status=status)


def checks(observed, table=None):
    if table is None:
        table = read(Path(__file__).resolve().parents[2] / 'printer_detection')
    validate(table)
    result = {}
    trusted_model = x4_model(observed)
    for model in MODELS:
        rows = [comparison(rule, observed.get('klipper_state' if rule['id'] == 'klipper' else rule['id']))
                for rule in table['models'].get(model, []) if rule['mode'] != 'ignore']
        required = [row['status'] for row in rows if row['mode'] == 'required']
        # The table may withhold identification, but cannot override the
        # independently verified X4 hardware boundary used for system actions.
        overall = ('unknown' if model == 'm1-pro' or not rows or trusted_model is None or 'unknown' in required else
                   'mismatch' if trusted_model != model or 'mismatch' in required else
                   'match' if required or any(row['status'] == 'match' for row in rows) else 'unknown')
        result[model] = dict(rows=rows, status=overall)
    return result
