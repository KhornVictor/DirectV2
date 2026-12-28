"""ANSI terminal color, Unicode glyph, and layout utilities."""

import ctypes
import os
import re
import shutil
import sys
from typing import Dict, Optional

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_COLOR_OVERRIDE: Optional[bool] = None
_VT_ENABLED: bool = False


def enable_vt_mode() -> bool:
    """Enable ANSI Virtual Terminal processing on Windows consoles."""
    global _VT_ENABLED
    if os.name != "nt":
        return True
    if _VT_ENABLED:
        return True

    try:
        kernel32 = ctypes.windll.kernel32
        enable_vt = 0x0004
        # Enable on stdout (-11) and stderr (-12) when attached to a console.
        enabled_any = False
        for std_id in (-11, -12):
            handle = kernel32.GetStdHandle(std_id)
            if handle in (0, -1):
                continue
            mode = ctypes.c_uint()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                if kernel32.SetConsoleMode(handle, mode.value | enable_vt):
                    enabled_any = True
        _VT_ENABLED = enabled_any
        return enabled_any
    except Exception:
        return False


def set_color_enabled(enabled: Optional[bool]) -> None:
    """Override automatic ANSI color detection (e.g., for --no-color)."""
    global _COLOR_OVERRIDE, USE_COLOR
    _COLOR_OVERRIDE = enabled
    USE_COLOR = use_color()


def use_color() -> bool:
    """Return True if ANSI color output should be emitted."""
    if _COLOR_OVERRIDE is not None:
        return _COLOR_OVERRIDE
    if os.getenv("NO_COLOR") is not None:
        return False
    force = os.getenv("FORCE_COLOR")
    if force is not None and force != "0":
        return True
    if os.getenv("TERM") == "dumb":
        return False
    return sys.stdout.isatty()


def supports_unicode() -> bool:
    """Return True if stdout encoding can safely render Unicode box glyphs."""
    encoding = (getattr(sys.stdout, "encoding", "") or "").lower()
    return "utf" in encoding


def glyphs() -> Dict[str, str]:
    """Return box-drawing and icon glyphs with ASCII fallback."""
    if supports_unicode():
        return {
            "tl": "╭",
            "tr": "╮",
            "bl": "╰",
            "br": "╯",
            "h": "─",
            "v": "│",
            "ptr": "▸",
            "ok": "✓",
            "miss": "✗",
            "warn": "!",
            "dot": "·",
            "diamond": "◆",
            "arrow": "→",
            "up": "↑",
            "down": "↓",
            "search": "/",
        }
    return {
        "tl": "+",
        "tr": "+",
        "bl": "+",
        "br": "+",
        "h": "-",
        "v": "|",
        "ptr": ">",
        "ok": "+",
        "miss": "x",
        "warn": "!",
        "dot": "|",
        "diamond": "*",
        "arrow": "->",
        "up": "^",
        "down": "v",
        "search": "/",
    }


# ANSI style constants
RESET: str = "\033[0m"
BOLD: str = "\033[1m"
DIM: str = "\033[2m"
REVERSE: str = "\033[7m"
RED: str = "\033[31m"
GREEN: str = "\033[32m"
YELLOW: str = "\033[33m"
BLUE: str = "\033[34m"
MAGENTA: str = "\033[35m"
CYAN: str = "\033[36m"
BRIGHT_BLACK: str = "\033[90m"
BRIGHT_RED: str = "\033[91m"
BRIGHT_GREEN: str = "\033[92m"
BRIGHT_YELLOW: str = "\033[93m"
BRIGHT_CYAN: str = "\033[96m"
BG_SELECT: str = "\033[48;5;238m"

# Enable VT processing on import for real Windows consoles
if sys.stdout.isatty():
    enable_vt_mode()

USE_COLOR: bool = use_color()


def color(text: str, style: str) -> str:
    """Format text with ANSI style if color output is enabled."""
    if use_color() and style:
        return f"{style}{text}{RESET}"
    return text


def strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences from text."""
    return _ANSI_RE.sub("", text)


def visible_len(text: str) -> int:
    """Return printable character length ignoring ANSI escape sequences."""
    return len(strip_ansi(text))


def term_width(default: int = 80) -> int:
    """Return usable terminal column width."""
    try:
        cols = shutil.get_terminal_size((default, 24)).columns
    except OSError:
        cols = default
    return max(40, cols)


def term_height(default: int = 24) -> int:
    """Return usable terminal row count."""
    try:
        lines = shutil.get_terminal_size((80, default)).lines
    except OSError:
        lines = default
    return max(12, lines)


def short_path(path: str, max_len: int) -> str:
    """Truncate a long path cleanly from the middle so drive and leaf stay visible."""
    if max_len <= 0 or len(path) <= max_len:
        return path
    ellipsis = "…" if supports_unicode() else "..."
    if max_len <= len(ellipsis) + 4:
        return path[: max(1, max_len - len(ellipsis))] + ellipsis
    keep = max_len - len(ellipsis)
    head = max(3, keep // 3)
    tail = keep - head
    return f"{path[:head]}{ellipsis}{path[-tail:]}"


def path_exists(path: str) -> bool:
    """Safely check whether a path exists, returning False on permission/OS errors."""
    try:
        return os.path.exists(path)
    except OSError:
        return False


def status_icon(exists: bool) -> str:
    """Return a colored existence indicator for a path."""
    g = glyphs()
    if exists:
        return color(g["ok"], GREEN)
    return color(g["miss"], YELLOW)


def format_panel(lines: list[str], width: Optional[int] = None) -> list[str]:
    """Render lines inside a rounded Unicode (or ASCII) border box."""
    g = glyphs()
    max_term = min(term_width(), 96)
    content_width = max((visible_len(line) for line in lines), default=0)
    box_width = width if width is not None else min(max_term, max(44, content_width + 4))
    inner = max(10, box_width - 2)

    top = color(f"{g['tl']}{g['h'] * inner}{g['tr']}", BRIGHT_BLACK)
    bottom = color(f"{g['bl']}{g['h'] * inner}{g['br']}", BRIGHT_BLACK)
    border_v = color(g["v"], BRIGHT_BLACK)

    rendered = [top]
    for line in lines:
        pad = max(0, inner - 2 - visible_len(line))
        rendered.append(f"{border_v} {line}{' ' * pad} {border_v}")
    rendered.append(bottom)
    return rendered


def format_keycap(key: str, label: str) -> str:
    """Format a compact keybinding hint like '[a] Add'."""
    return f"{color(key, BOLD + CYAN)} {color(label, DIM)}"


def hide_cursor() -> None:
    """Hide terminal cursor when stdout is a TTY."""
    if use_color() and sys.stdout.isatty():
        sys.stdout.write("\033[?25l")
        sys.stdout.flush()


def show_cursor() -> None:
    """Restore terminal cursor when stdout is a TTY."""
    if sys.stdout.isatty():
        sys.stdout.write("\033[?25h")
        sys.stdout.flush()
