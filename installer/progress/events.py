"""Process-local reporting hook; never changes the download or print guard."""
from contextlib import contextmanager

_sink = None

@contextmanager
def reporting(sink):
    global _sink
    prior = _sink
    _sink = sink
    try:
        yield
    finally:
        _sink = prior

def emit(phase, component=None, done=None, total=None):
    if _sink is not None:
        _sink(phase, component, done, total)

def current_sink():
    return _sink
