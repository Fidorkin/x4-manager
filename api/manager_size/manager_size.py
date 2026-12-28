"""Measure allocated disk space of the Manager workspace, without following links."""
from functools import lru_cache
import os
import subprocess
import threading
import time

CACHE_SECONDS = 60


def allocated_bytes(root, runner=subprocess.run):
    """GNU du is available on Debian 10–12; count hard links only once."""
    try:
        result = runner(
            ['/usr/bin/du', '-P', '-x', '-s', '-B1', '--', os.fspath(root)],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=8, check=True, universal_newlines=True,
        )
        value = int(result.stdout.split('\t', 1)[0])
        return value if value >= 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


class SizeReader:
    def __init__(self, root, measure=allocated_bytes, clock=time.monotonic):
        self.root, self.measure, self.clock = root, measure, clock
        self.lock = threading.Lock()
        self.value = None
        self.expires = float('-inf')

    def read(self):
        with self.lock:
            if self.clock() >= self.expires:
                self.value = self.measure(self.root)
                self.expires = self.clock() + CACHE_SECONDS
            return self.value


@lru_cache(maxsize=1)
def reader(root):
    return SizeReader(root)


def handle(handler):
    from runtime_paths import ROOT
    if handler.path != '/api/manager-size':
        return handler._send_json(400, {'error': 'invalid_query'})
    return handler._send_json(200, {'bytes': reader(ROOT).read()})
