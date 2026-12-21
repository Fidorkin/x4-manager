# Embedded into manager_cards.py by installer/build.py.
import threading

_catalog_pending = False
_catalog_online = False
_catalog_epoch = 0
_catalog_mode = None


def _observe_catalog_mode(enabled, force=False):
    """Call under LOCK. Invalidate results from any earlier connection mode."""
    global last_sync, _catalog_epoch, _catalog_mode, _catalog_online
    if force or enabled != _catalog_mode:
        _catalog_epoch += 1
        _catalog_mode = enabled
        _catalog_online = False
        last_sync = 0


def set_catalog_mode(enabled):
    with LOCK:
        portable.set_online(STATE.parent,enabled)
        _observe_catalog_mode(enabled,force=True)


def _refresh_catalog(epoch):
    global last_sync, _catalog_pending, _catalog_online
    try:
        # The request may have been queued just before OFFLINE was selected.
        with LOCK:
            if epoch != _catalog_epoch or not server_enabled():
                return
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
            if epoch == _catalog_epoch:
                _catalog_online = False
    finally:
        with LOCK:
            # An obsolete response must not delay the next online refresh.
            if epoch == _catalog_epoch and server_enabled():
                last_sync = time.monotonic()
            _catalog_pending = False


def sync(install=None):
    global _catalog_pending
    with LOCK:
        if install:
            raise PermissionError("use_portable_updater")
        state = installed_state(STATE)
        enabled = server_enabled()
        _observe_catalog_mode(enabled)
        if enabled and not _catalog_pending and (not last_sync or time.monotonic()-last_sync >= 25):
            _catalog_pending = True
            try:
                threading.Thread(target=_refresh_catalog,args=(_catalog_epoch,),daemon=True).start()
            except RuntimeError:
                _catalog_pending = False
                raise
        return dict(state,online=enabled and _catalog_online,server_enabled=enabled,catalog_pending=enabled and _catalog_pending)
