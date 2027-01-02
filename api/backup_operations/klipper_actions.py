"""Same-origin local API operations for the independent Klipper backup card."""
import json
from . import klipper_files as files
from .klipper_paths import config_root
from .user_backups import b
from installer.printer_safety.check_print_state import PrintMonitor, print_state

ACTIONS={'klipper-config-list','klipper-config-backup','klipper-config-transfer'}


def action(app,command,body):
    if body!=({} if command=='klipper-config-list' else {'confirm':True}):
        raise ValueError('invalid_request')
    with b.locked(app) as (root,device):
        source=config_root(root)
        folder=files.storage(root,False)
        if command=='klipper-config-list':
            return dict(files.listing(source,folder),printer_state=print_state())
        monitor=PrintMonitor()
        monitor.fresh()
        folder=files.storage(root,True)
        if command=='klipper-config-backup':
            result=files.snapshot(source,folder,monitor)
        elif command=='klipper-config-transfer':
            result=files.move_automatic(source,files.printer_storage(folder,True),monitor)
        else:
            raise ValueError('invalid_request')
        return dict(files.listing(source,folder),result=result,printer_state=print_state())


def handle(handler,app,command,length,lock):
    if not 0<length<=128:
        raise ValueError('invalid_request')
    raw=handler.rfile.read(length)
    if len(raw)!=length:
        raise ValueError('invalid_request')
    try:
        with lock:
            result=action(app,command,json.loads(raw))
        return handler._send_json(200,result)
    except (OSError,ValueError,RuntimeError,KeyError,TypeError):
        return handler._send_json(409,{'error':'klipper_config_unavailable'})
