#!/usr/bin/env python3
"""Small terminal progress displays that work in PuTTY and ordinary SSH."""

from __future__ import annotations

import sys
import time


def _size(value: int) -> str:
    amount = float(max(0, value))
    for unit in ("B", "KiB", "MiB", "GiB"):
        if amount < 1024 or unit == "GiB":
            return "{} {}".format(int(amount) if unit == "B" else "{:.1f}".format(amount), unit)
        amount /= 1024
    return "0 B"


class DownloadProgress:
    """Render a throttled, single-line byte/percent progress bar."""

    def __init__(self, label: str, total: int, width: int = 24) -> None:
        self.label = label
        self.total = max(0, int(total))
        self.width = max(8, int(width))
        self.last_percent = -1
        self.last_update = 0.0
        self.closed = False
        self.update(0, force=True)

    def update(self, completed: int, force: bool = False) -> None:
        if self.closed:
            return
        completed = max(0, int(completed))
        percent = min(100, int(completed * 100 / self.total)) if self.total else 0
        now = time.monotonic()
        if not force and percent == self.last_percent and now - self.last_update < 0.5:
            return
        filled = int(self.width * percent / 100)
        bar = "#" * filled + "-" * (self.width - filled)
        total_text = _size(self.total) if self.total else "размер неизвестен"
        sys.stdout.write("\r{} [{}] {:3d}% {} / {}".format(
            self.label, bar, percent, _size(completed), total_text
        ))
        sys.stdout.flush()
        self.last_percent = percent
        self.last_update = now

    def finish(self, message: str) -> None:
        if self.closed:
            return
        sys.stdout.write("\n{}\n".format(message))
        sys.stdout.flush()
        self.closed = True


def report_step(state: str, label: str) -> None:
    """Print clear installer stage transitions without terminal color codes."""
    if state == "start":
        sys.stdout.write("\n[>] {}…\n".format(label))
    elif state == "done":
        sys.stdout.write("[OK] {}\n".format(label))
    elif state == "failed":
        sys.stdout.write("[ОШИБКА] {}\n".format(label))
    else:
        return
    sys.stdout.flush()
