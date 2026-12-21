"""Locate an independent installer kit or the installed service tree."""
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
_marker = BASE/'app/.split_runtime'
INSTALLED = (_marker.is_file() and not _marker.is_symlink()
             and _marker.read_text() in ('printer_data\nservices\n','printer_data\nservices\nstate\n','printer_data\nservices\nstate\nstorage\n','printer_data\nservices\nstate\nstorage\ndownload\n'))
CORE = (BASE/'app' if INSTALLED else BASE)/'core'
UPDATER = BASE/'installer'/'update'
BACKUP_CODE=BASE/'installer/backup'
RECOVERY_CODE=BASE/'installer/recovery'


def require_kit():
    if INSTALLED or (BASE/'.split_runtime').exists() or (BASE/'.split_runtime').is_symlink():
        raise ValueError('Run from a separate verified, unpacked kit')
