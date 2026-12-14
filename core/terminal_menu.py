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
    cyan = "\x1b[1;36m" if color else ""
    blue = "\x1b[1;37;44m" if color else ""
    reset = "\x1b[0m" if color else ""
    lines = [cyan + "X4 MANAGER | УСТАНОВЩИК" + reset]
    lines.extend(cyan + line + reset for line in textwrap.wrap(title, width))
    lines.extend(textwrap.wrap(subtitle, width))
    lines.append("")
    for index, (label, _value) in enumerate(choices):
        marker = "> " if index == selected else "  "
        prefix = "{}{}. ".format(marker, index + 1)
        indent = " " * len(prefix)
        wrapped = textwrap.wrap(label, width - len(prefix)) or [""]
        style = blue if index == selected else ""
        for line_index, line in enumerate(wrapped):
            lines.append(style + (prefix if line_index == 0 else indent) + line + reset)
    lines.append("")
    lines.extend(textwrap.wrap("Стрелки: выбор | Enter: OK | Esc / Q: отмена", width))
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
    if (sys.stdin.isatty() and sys.stdout.isatty()
            and os.environ.get("TERM") not in {None, "", "dumb"}):
        try:
            fd = sys.stdin.fileno()
            output_fd = sys.stdout.fileno()
            size = os.get_terminal_size(output_fd)
            previous = termios.tcgetattr(fd)
        except (OSError, termios.error):
            pass
        else:
            width = size.columns - 1
            color = not os.environ.get("NO_COLOR")
            if width >= 29:
                lines = _menu_lines(title, subtitle, options, 0, width, color)
                if len(lines) < size.lines:
                    return _arrow_choice(fd, output_fd, size, previous,
                                         title, subtitle, options, width, color, lines)
    try:
        return _numbered_choice(title, subtitle, options)
    except (EOFError, KeyboardInterrupt):
        return None


def _arrow_choice(fd: int, output_fd: int, size: os.terminal_size, previous: list,
                  title: str, subtitle: str, options: list[Tuple[str, Any]],
                  width: int, color: bool, lines: list[str]) -> Optional[Any]:
    selected = 0
    try:
        tty.setraw(fd)
        sys.stdout.write("\r\n\x1b[?25l")
        while True:
            # Raw mode disables ONLCR, so a plain LF would keep the previous column.
            sys.stdout.write("\r\n".join("\x1b[2K" + line for line in lines))
            sys.stdout.flush()

            key = _read_key(fd)
            if not key or key in {"ESC", "q", "Q", "\x03", "\x04"}:
                return None
            if key in {"\r", "\n"}:
                return options[selected][1]
            if key.isdigit() and key != "0":
                index = int(key) - 1
                if index < len(options):
                    return options[index][1]
            if os.get_terminal_size(output_fd) != size:
                break
            if key == "UP":
                selected = (selected - 1) % len(options)
            elif key == "DOWN":
                selected = (selected + 1) % len(options)
            sys.stdout.write("\r\x1b[{}A".format(len(lines) - 1))
            lines = _menu_lines(title, subtitle, options, selected, width, color)
    except (OSError, termios.error, KeyboardInterrupt):
        return None
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, previous)
        sys.stdout.write("\x1b[?25h\n")
        sys.stdout.flush()
    try:
        return _numbered_choice(title, subtitle, options)
    except (EOFError, KeyboardInterrupt):
        return None
