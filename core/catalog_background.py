# Embedded into manager_cards.py by installer/build.py.
import threading

_catalog_pending = False
_catalog_online = False
_catalog_epoch = 0

def _refresh_catalog(epoch):
    global last_sync, _catalog_pending, _catalog_online
    try:
        latest = fetch()
        check_catalog(latest)
        with LOCK:
            if not server_enabled() or epoch != _catalog_epoch:
                return
            state = read_json(STATE)
            if latest["revision"] < state["revision"]:
                raise ValueError("stale revision")
            state["revision"] = latest["revision"]
            state["catalog"] = latest["catalog"]
            save(STATE, catalog_state(state))
            _catalog_online = True
    except (OSError, ValueError, KeyError, TypeError):
        with LOCK:
            _catalog_online = False
    finally:
        with LOCK:
            last_sync = time.monotonic()
            _catalog_pending = False

def sync(install=None):
    global _catalog_pending, _catalog_online, _catalog_epoch
    with LOCK:
        if install:
            raise PermissionError("use_portable_updater")
        state = installed_state(STATE)
        enabled = server_enabled()
        if not enabled:
            _catalog_online = False
            _catalog_epoch += 1
        elif not _catalog_pending and (not last_sync or time.monotonic()-last_sync >= 25):
            _catalog_pending = True
            threading.Thread(target=_refresh_catalog,args=(_catalog_epoch,),daemon=True).start()
        return dict(state,online=enabled and _catalog_online,server_enabled=enabled,catalog_pending=enabled and _catalog_pending)
