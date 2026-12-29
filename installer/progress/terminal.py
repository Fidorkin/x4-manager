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
    drawn = False
    try:
        tty.setcbreak(fd)
        while True:
            remaining = None if deadline is None else max(0, deadline - time.monotonic())
            countdown = '' if remaining is None else ' (%ds)' % (remaining + .999)
            lines = ['Language / Язык:',
                     ('> ' if selected == 0 else '  ') + 'English',
                     ('> ' if selected == 1 else '  ') + 'Русский',
                     '↑ ↓  Enter' + countdown]
            if drawn:
                output.write('\r\x1b[3A')
            output.write('\n'.join('\r\x1b[2K' + line for line in lines))
            output.flush()
            drawn = True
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
    """One current stage, with a live TTY line and plain-text redirected logs."""
    def __init__(self, language='en', stream=None, clock=time.monotonic):
        self.labels = json.loads(pkgutil.get_data('installer.progress', 'languages/%s.json' %
                                                 (language if language in LANGUAGES else 'en')))
        self.stream = stream or sys.stdout
        self.clock = clock
        self.start = self.last = self.clock()
        self.previous = None
        self.stage_started = self.start
        self.stage_text = ''
        self.download_started = self.start
        self.download_base = 0
        self.download_progress = None
        self.line_open = False
        self.tty = self.stream.isatty() and os.environ.get('TERM') != 'dumb'
        self.lock = threading.RLock()

    def text(self, key, detail=''):
        return '[X4] ' + self.labels.get(key, key) + (': ' + detail if detail else '')

    def commit(self):
        if self.line_open:
            self.stream.write('\n')
            self.stream.flush()
            self.line_open = False

    def handoff(self):
        """Finish a line before another process begins writing to this terminal."""
        with self.lock:
            self.commit()
            self.previous = None
            self.stage_text = ''

    def render(self, line):
        # Do not rewrite wrapped lines or lines that can receive subprocess output.
        try:
            columns = os.get_terminal_size(self.stream.fileno()).columns or 80
        except (OSError, ValueError, AttributeError):
            columns = 80
        live = self.tty and len(line) < columns and self.previous and self.previous[0] != 'provision'
        if live:
            self.stream.write('\r\x1b[2K' + line)
            self.line_open = True
        else:
            self.commit()
            self.stream.write(line + '\n')
        self.stream.flush()
        self.last = self.clock()

    def say(self, key, detail=''):
        with self.lock:
            self.handoff()
            print(self.text(key, detail), file=self.stream, flush=True)
            self.last = self.clock()

    def report(self, phase, component=None, done=None, total=None):
        with self.lock:
            # Metadata and byte events describe the same download, not two stages.
            stage = 'download' if phase == 'download_bytes' else phase
            current = (stage, component)
            now = self.clock()
            changed = current != self.previous
            if changed:
                self.commit()
                self.previous = current
                self.stage_started = self.download_started = now
                self.download_base = 0
                self.download_progress = None
                self.stage_text = self.text(stage, str(component or ''))
            if phase == 'download_bytes' and isinstance(done, int) and isinstance(total, int) and total > 0 and 0 <= done <= total:
                progress = (done, total)
                if self.download_progress and done < self.download_progress[0]:
                    self.download_started = now
                    self.download_base = done
                    self.download_progress = None
                elapsed = now - self.download_started
                rate = "%.1f KiB/s" % (max(0, done - self.download_base) / elapsed / 1024) if elapsed > .05 else "— KiB/s"
                text = self.text(stage, '%s %d%%  %d / %d B  %s' %
                                 (component or '', min(100, 100*done//total), done, total, rate))
                if self.download_progress != progress and (changed or self.download_progress is None or now - self.last >= 1 or done == total):
                    self.stage_text = text
                    self.render(text)
                    self.download_progress = progress
            elif changed:
                self.render(self.stage_text)
            # Duplicate stage events and identical byte counters do not create a line.

    def heartbeat(self):
        with self.lock:
            if self.stage_text and self.clock() - self.last >= 5:
                elapsed = int(self.clock() - self.stage_started)
                self.render(self.stage_text + ' · %d s' % elapsed)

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
