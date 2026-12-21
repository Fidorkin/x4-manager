"""Read-only, fail-closed print-state query for maintenance operations (Python 3.7+)."""
from http.client import HTTPConnection, HTTPException
import json

QUERY = ('/printer/objects/query?webhooks&print_stats&pause_resume'
         '&idle_timeout&virtual_sdcard')


class PrintBlocked(RuntimeError):
    """The printer is active or its state cannot be reliably established."""


def classify(status):
    """Return a conservative stable status; never infer idle from one signal."""
    try:
        state = status['print_stats']['state']
        paused = status['pause_resume']['is_paused']
        task = status['virtual_sdcard']['is_active']
        idle = status['idle_timeout']['state']
        klipper = status['webhooks']['state']
        if type(paused) is not bool or type(task) is not bool:
            return 'unknown'
        if state == 'paused' or paused:
            return 'paused'
        if state == 'printing' or task:
            return 'printing'
        if klipper != 'ready' or state not in ('standby','complete','cancelled'):
            return 'unknown'
        if idle == 'Printing':
            return 'busy'
        return 'idle' if idle in ('Idle','Ready') else 'unknown'
    except (KeyError, TypeError, AttributeError):
        return 'unknown'


def print_state(connection=HTTPConnection):
    conn = None
    try:
        conn = connection('127.0.0.1', 7125, timeout=2)
        conn.request('GET', QUERY)
        response = conn.getresponse()
        raw = response.read(65537)
        if response.status != 200 or len(raw)>65536:
            return 'unknown'
        return classify(json.loads(raw)['result']['status'])
    except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return 'unknown'
    finally:
        if conn is not None:
            conn.close()


def require_idle():
    state = print_state()
    if state != 'idle':
        raise PrintBlocked('printer_' + state)
    return state


class PrintMonitor:
    """Rate-limit checks inside fast local loops; force a fresh check at every phase boundary."""
    def __init__(self, check=require_idle, interval=0.75, clock=None):
        import time
        self.check=check
        self.interval=interval
        self.clock=clock or time.monotonic
        self.last=None

    def __call__(self, force=False):
        now=self.clock()
        if force or self.last is None or now-self.last>=self.interval:
            self.check()
            self.last=self.clock()

    def fresh(self):
        self(force=True)
