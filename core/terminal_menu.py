#!/usr/bin/env python3
"""Keyboard-driven ANSI menus for the PuTTY/SSH installer."""

from __future__ import annotations

import os
import select
import sys
import termios
import textwrap
import tty
from typing import Any, Iterable, Optional, Tuple


ESC = "\x1b"


def _read_byte(fd: int, timeout: float = 0.1) -> str:
    ready, _, _ = select.select([fd], [], [], timeout)
    if not ready:
        return ""
    try:
        return os.read(fd, 1).decode("utf-8", "ignore")
    except OSError:
        return ""


def _read_key(fd: int) -> str:
    key = _read_byte(fd, timeout=None)  # type: ignore[arg-type]
    if key != ESC:
        return key
    second = _read_byte(fd)
    if second in {"[", "O"}:
        third = _read_byte(fd)
        if third == "A":
            return "UP"
        if third == "B":
            return "DOWN"
    return "ESC"


def _menu_lines(title: str, subtitle: str,
                choices: list[Tuple[str, Any]], selected: int,
                width: int, color: bool) -> list[str]:
    inner = width - 4
    cyan = "\x1b[1;36m" if color else ""
    blue = "\x1b[1;37;44m" if color else ""
    reset = "\x1b[0m" if color else ""
    top = "┌" + "─" * (width - 2) + "┐"
    divider = "├" + "─" * (width - 2) + "┤"
    bottom = "└" + "─" * (width - 2) + "┘"
    lines = [top]

    def row(content: str, style: str = "") -> str:
        content = content[:inner].ljust(inner)
        return "│ " + style + content + reset + " │"

    lines.append(row("X4 MANAGER  •  УСТАНОВЩИК", cyan))
    lines.append(row(title, cyan))
    if subtitle:
        for text in textwrap.wrap(subtitle, width=inner) or [""]:
            lines.append(row(text))
    lines.append(divider)
    for index, (label, _value) in enumerate(choices):
        prefix = "❯ " if index == selected else "  "
        number = "{}. ".format(index + 1)
        wrapped = textwrap.wrap(label, width=inner - len(prefix) - len(number)) or [""]
        for line_index, text in enumerate(wrapped):
            if line_index == 0:
                content = prefix + number + text
            else:
                content = " " * (len(prefix) + len(number)) + text
            lines.append(row(content, blue if index == selected else ""))
    lines.append(divider)
    lines.append(row("↑ / ↓ — выбрать   Enter — подтвердить   Esc / Q — отмена"))
    lines.append(bottom)
    return lines


def _numbered_choice(title: str, subtitle: str,
                     choices: list[Tuple[str, Any]]) -> Optional[Any]:
    print("\n{}".format(title))
    if subtitle:
        print(subtitle)
    for index, (label, _value) in enumerate(choices, 1):
        print("  {}. {}".format(index, label))
    answer = input("Выбор (номер или Enter для отмены): ").strip()
    if not answer:
        return None
    try:
        index = int(answer) - 1
    except ValueError:
        return None
    return choices[index][1] if 0 <= index < len(choices) else None


def select_menu(title: str, choices: Iterable[Tuple[str, Any]],
                subtitle: str = "") -> Optional[Any]:
    """Return the selected value; None means the user cancelled the menu.

    Arrow keys and Enter are used in an interactive PuTTY/SSH terminal. Numeric
    shortcuts remain available; non-PTY callers receive a simple numbered menu.
    """
    options = list(choices)
    if not options:
        return None
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        try:
            return _numbered_choice(title, subtitle, options)
        except (EOFError, KeyboardInterrupt):
            return None

    fd = sys.stdin.fileno()
    try:
        previous = termios.tcgetattr(fd)
    except (OSError, termios.error):
        return _numbered_choice(title, subtitle, options)

    selected = 0
    rendered = 0
    color = bool(os.environ.get("TERM") != "dumb" and not os.environ.get("NO_COLOR"))
    width = 78
    sys.stdout.write("\n\x1b[?25l")
    sys.stdout.flush()
    try:
        tty.setraw(fd)
        while True:
            lines = _menu_lines(title, subtitle, options, selected, width, color)
            if rendered:
                sys.stdout.write("\r\x1b[{}F\x1b[J".format(rendered))
            sys.stdout.write("\n".join(lines) + "\n")
            sys.stdout.flush()
            rendered = len(lines)

            key = _read_key(fd)
            if not key:
                return None
            if key == "UP":
                selected = (selected - 1) % len(options)
            elif key == "DOWN":
                selected = (selected + 1) % len(options)
            elif key in {"\r", "\n"}:
                return options[selected][1]
            elif key in {"ESC", "q", "Q", "\x03", "\x04"}:
                return None
            elif key.isdigit() and key != "0":
                index = int(key) - 1
                if 0 <= index < len(options):
                    return options[index][1]
    except (OSError, termios.error, KeyboardInterrupt):
        return None
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, previous)
        sys.stdout.write("\x1b[?25h\n")
        sys.stdout.flush()
