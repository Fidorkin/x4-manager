"""Localized PuTTY status display. No privileged operations or credential handling."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import pkgutil
import select
import sys
import termios
import time
import threading
import tty

from installer.verification.local_inventory import safe_path
from installer.state.operation_state import atomic_json

LANGUAGES = ('en', 'ru')

def saved_language(root):
    try:
        path = safe_path(root, 'data/installer/terminal_language.json')
        if path.is_file() and path.stat().st_size <= 64:
            value = json.loads(path.read_text())
            if value in LANGUAGES:
                return value
    except (OSError, ValueError):
        pass
    return 'en'

def save_language(root, language):
    try:
        path = safe_path(root, 'data/installer/terminal_language.json')
        if path.parent.is_dir():
            atomic_json(path, language)
    except (OSError, ValueError):
        pass

def choose_language(root, input_stream=None, output=None):
    input_stream = input_stream or sys.stdin
    output = output or sys.stdout
    if not input_stream.isatty() or not output.isatty():
        return 'en'
    selected = LANGUAGES.index(saved_language(root))
    fd = input_stream.fileno()
    old = termios.tcgetattr(fd)
    deadline = time.monotonic() + 10
    try:
        tty.setcbreak(fd)
        while True:
            remaining = None if deadline is None else max(0, deadline - time.monotonic())
            countdown = '' if remaining is None else ' (%ds)' % (remaining + .999)
            output.write('\r\x1b[2KLanguage / Язык: %s English  %s Русский  ↑ ↓ Enter%s' %
                         ('>' if selected == 0 else ' ', '>' if selected == 1 else ' ', countdown))
            output.flush()
            if remaining == 0:
                return LANGUAGES[selected]
            if not select.select([fd], [], [], min(1, remaining) if remaining is not None else None)[0]:
                continue
            key = os.read(fd, 1)
            if key in (b'\r', b'\n'):
                return LANGUAGES[selected]
            if key == b'\x1b':
                suffix = b''
                for _ in range(2):
                    if select.select([fd], [], [], .12)[0]:
                        suffix += os.read(fd, 1)
                if suffix in (b'[A', b'[B', b'OA', b'OB'):
                    selected = 1 - selected
                    deadline = None
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        output.write('\n'); output.flush()

class Terminal:
    def __init__(self, language='en', stream=None, clock=time.monotonic):
        self.labels = json.loads(pkgutil.get_data('installer.progress', 'languages/%s.json' %
                                                 (language if language in LANGUAGES else 'en')))
        self.stream = stream or sys.stdout
        self.clock = clock
        self.start = self.last = self.clock()
        self.previous = None
        self.download_started = self.start
        self.download_base = 0

    def say(self, key, detail=''):
        print('[X4] ' + self.labels.get(key, key) + (': ' + detail if detail else ''),
              file=self.stream, flush=True)
        self.last = self.clock()

    def report(self, phase, component=None, done=None, total=None):
        current = (phase, component)
        now = self.clock()
        if phase == 'download_bytes' and isinstance(done, int) and isinstance(total, int) and total > 0:
            if current != self.previous or done < self.download_base:
                self.download_started = now
                self.download_base = done
            elapsed = now - self.download_started
            rate = "%.1f KiB/s" % (max(0, done - self.download_base) / elapsed / 1024) if elapsed > .05 else "— KiB/s"
            if current != self.previous or now - self.last >= 1 or done == total:
                self.say(phase, '%s %d%%  %d / %d B  %s' %
                         (component or '', min(100, 100*done//total), done, total, rate))
        elif current != self.previous or now - self.last >= 5:
            self.say(phase, str(component or ''))
        self.previous = current

    def heartbeat(self):
        if self.clock() - self.last >= 5:
            self.say('still_working')

    @contextmanager
    def pulse(self):
        stop=threading.Event()
        def tick():
            while not stop.wait(1):
                self.heartbeat()
        thread=threading.Thread(target=tick,daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join()

    def finish(self, phase, detail=''):
        self.say(phase, detail)
        self.say('elapsed', '%.1f s' % (self.clock() - self.start))
