"""Interactive terminal UI and prompt fallback for Direct shortcut manager."""

import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from direct.colors import (
    BOLD,
    BRIGHT_BLACK,
    CYAN,
    DIM,
    GREEN,
    RED,
    REVERSE,
    YELLOW,
    color,
    enable_vt_mode,
    format_keycap,
    format_panel,
    glyphs,
    hide_cursor,
    path_exists,
    short_path,
    show_cursor,
    status_icon,
    term_height,
    term_width,
    use_color,
    visible_len,
)
from direct.config import (
    DEFAULT_CONFIG_FILENAME,
    get_caller_cwd as _get_caller_cwd_path,
    get_global_config_path,
    get_settings_path,
    resolve_config_input,
    save_paths,
    set_global_config_path,
    validate_config_file,
)
from direct.manager import PathManager


def _app_version() -> str:
    """Return Direct version without causing a circular import."""
    try:
        from direct import __version__

        return __version__
    except Exception:
        return "0.1.0"


def get_caller_cwd() -> str:
    """Return working directory from DIRECT_CALLER_DIR or fallback to cwd."""
    return str(_get_caller_cwd_path())


def _pause(message: str = "Press Enter to continue...") -> None:
    """Wait for Enter without crashing on Ctrl+C/EOF."""
    try:
        input(color(f"\n{message}", DIM))
    except (KeyboardInterrupt, EOFError):
        pass


def _ok(message: str) -> None:
    g = glyphs()
    print(f"{color(g['ok'], BOLD + GREEN)} {color('SUCCESS', BOLD + GREEN)}: {message}")


def _warn(message: str) -> None:
    g = glyphs()
    print(f"{color(g['warn'], BOLD + YELLOW)} {color('WARNING', BOLD + YELLOW)}: {message}")


def _err(message: str) -> None:
    g = glyphs()
    print(f"{color(g['miss'], BOLD + RED)} {color('ERROR', BOLD + RED)}: {message}")


def _section(title: str) -> None:
    g = glyphs()
    print(f"\n{color(g['diamond'], BRIGHT_BLACK)} {color(title, BOLD + CYAN)}")


def _warn_if_env_override() -> None:
    """Warn if DIRECT_CONFIG is overriding the global pointer in this session."""
    if env_override := os.getenv("DIRECT_CONFIG"):
        _warn(
            f"DIRECT_CONFIG is set ('{env_override}') and overrides the global pointer in this session."
        )


def open_directory(path: str) -> Tuple[bool, str]:
    """Open a directory in the system file manager."""
    target = Path(path)
    if not target.exists():
        return False, f"Directory not found: {path}"
    try:
        if os.name == "nt":
            os.startfile(str(target))  # type: ignore[attr-defined]
        else:
            import subprocess

            opener = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.Popen([opener, str(target)])
        return True, f"Opened '{path}'"
    except Exception as exc:
        return False, f"Could not open '{path}': {exc}"


def get_indexed_paths(paths: Dict[str, str]) -> List[Tuple[int, str, str]]:
    """Return paths as a sorted list of (index, key, path) tuples."""
    sorted_items = sorted(paths.items(), key=lambda item: item[0].lower())
    return [(i, k, v) for i, (k, v) in enumerate(sorted_items, start=1)]


def filter_indexed(
    indexed: List[Tuple[int, str, str]], query: str
) -> List[Tuple[int, str, str]]:
    """Filter and rank shortcuts by numeric index, key prefix/substring, or path."""
    cleaned = query.strip().lower()
    if not cleaned:
        return indexed

    exact_num: List[Tuple[int, str, str]] = []
    key_prefix: List[Tuple[int, str, str]] = []
    key_sub: List[Tuple[int, str, str]] = []
    path_sub: List[Tuple[int, str, str]] = []

    for item in indexed:
        num, key, path = item
        k_low = key.lower()
        p_low = path.lower()
        if cleaned.isdigit() and num == int(cleaned):
            exact_num.append(item)
        elif k_low.startswith(cleaned):
            key_prefix.append(item)
        elif cleaned in k_low:
            key_sub.append(item)
        elif cleaned in p_low:
            path_sub.append(item)

    return exact_num + key_prefix + key_sub + path_sub


def find_by_number_or_name(
    user_input: str, indexed: List[Tuple[int, str, str]]
) -> Optional[Tuple[str, str]]:
    """Match user input against index numbers or key names."""
    cleaned = user_input.strip()
    if not cleaned:
        return None

    if cleaned.isdigit():
        idx = int(cleaned)
        for num, key, path in indexed:
            if num == idx:
                return key, path
        return None

    lookup = cleaned.lower()
    for _, key, path in indexed:
        if key.lower() == lookup:
            return key, path
    return None


def build_header_panel(
    indexed: List[Tuple[int, str, str]],
    config_path: Path,
    title: str = "Direct",
) -> List[str]:
    """Build the rounded header card with stats and active config path."""
    g = glyphs()
    width = min(term_width(), 96)
    inner = max(10, width - 4)

    total = len(indexed)
    valid = sum(1 for _, _, p in indexed if path_exists(p))
    missing = total - valid

    left = f"{color(g['diamond'], BOLD + CYAN)} {color(title, BOLD)}  {color('v' + _app_version(), DIM)}"
    count_label = "path" if total == 1 else "paths"
    parts = [f"{total} {count_label}"]
    if total:
        parts.append(color(f"{valid} {g['ok']}", GREEN))
        if missing:
            parts.append(color(f"{missing} {g['miss']}", YELLOW))
    right = f" {color(g['dot'], BRIGHT_BLACK)} ".join(parts)

    gap = max(2, inner - visible_len(left) - visible_len(right))
    top_line = f"{left}{' ' * gap}{right}"

    cfg_text = str(config_path)
    if not config_path.is_file():
        cfg_line = f"  {color('cfg', DIM)} {color(short_path(cfg_text, max(16, inner - 18)), YELLOW)} {color('(not found)', YELLOW)}"
    else:
        cfg_line = f"  {color(short_path(cfg_text, max(16, inner - 2)), DIM)}"

    return format_panel([top_line, cfg_line], width=width)


def print_table(
    indexed: List[Tuple[int, str, str]],
    config_path: Optional[Path] = None,
    show_header_label: bool = True,
) -> None:
    """Print the formatted list of shortcuts with status indicators."""
    g = glyphs()
    if config_path is not None and (use_color() or show_header_label):
        print()
        for line in build_header_panel(indexed, config_path):
            print(line)

    if show_header_label:
        print(f"\n{color('Available paths', BOLD + CYAN)}:")

    if not indexed:
        print(f"  {color('(No paths configured)', DIM)}")
        return

    cols = min(term_width(), 96)
    key_width = max(len(key) for _, key, _ in indexed)
    num_width = max(2, len(str(len(indexed))))
    max_path_len = max(18, cols - num_width - key_width - 10)

    for index, key, value in indexed:
        exists = path_exists(value)
        number = color(str(index).rjust(num_width), DIM)
        key_label = color(key.ljust(key_width), GREEN if exists else YELLOW)
        dot = status_icon(exists)
        shown_path = short_path(value, max_path_len)
        path_text = shown_path if exists else color(shown_path, DIM)
        print(f"  {number}. {key_label} {dot} {color(g['arrow'], BRIGHT_BLACK)} {path_text}")


def setup_config(manager: PathManager) -> bool:
    """Prompt to create or attach a path.toml file when none is available.

    Returns:
        bool: True if a configuration file is ready, False if the user cancelled.
    """
    caller_dir = _get_caller_cwd_path()
    default_path = caller_dir / DEFAULT_CONFIG_FILENAME

    g = glyphs()
    lines = [
        f"{color(g['diamond'], BOLD + CYAN)} {color('Direct Setup', BOLD)}  {color('Configuration file needed', DIM)}"
    ]
    if os.getenv("DIRECT_CONFIG") or get_global_config_path() is not None:
        lines.append(
            f"  {color('Missing:', YELLOW)} {short_path(str(manager.config_path), 76)}"
        )
    else:
        lines.append(f"  {color('No path.toml configuration file found.', YELLOW)}")
    lines.append(f"  {color('Default (./):', DIM)} {short_path(str(default_path), 72)}")

    print()
    for line in format_panel(lines):
        print(line)

    while True:
        try:
            raw_input = input(
                f"{color('Config path or name', BOLD)} "
                f"[Enter for './', 'q' to quit]: "
            ).strip()
        except (KeyboardInterrupt, EOFError):
            print()
            return False

        if raw_input.lower() in ("q", "quit", "exit"):
            print("Cancelled.")
            return False

        target_path = (
            default_path
            if not raw_input
            else resolve_config_input(raw_input, base_dir=caller_dir)
        )

        if target_path.exists():
            if not target_path.is_file():
                _err(f"'{target_path}' exists and is not a file.")
                continue
            ok, err, parsed_paths = validate_config_file(target_path)
            if not ok:
                _err(f"Invalid TOML in '{target_path}': {err}")
                continue
            try:
                settings_file = set_global_config_path(target_path)
            except OSError as exc:
                _err(f"Could not save global config pointer: {exc}")
                continue
            manager.set_config_path(target_path, paths=parsed_paths)
            _ok(f"Using existing config '{target_path}'")
            print(f"  {color('Global pointer:', DIM)} {settings_file}")
            _warn_if_env_override()
            return True

        try:
            save_paths({}, config_file=target_path)
            settings_file = set_global_config_path(target_path)
        except OSError as exc:
            _err(f"Could not create config '{target_path}': {exc}")
            continue

        manager.set_config_path(target_path, paths={})
        _ok(f"Created config '{target_path}'")
        print(f"  {color('Global pointer:', DIM)} {settings_file}")
        _warn_if_env_override()
        return True


def do_config(manager: PathManager) -> None:
    """Interactively view, register, relocate, or rename the active config file."""
    current_path = manager.config_path
    settings_path = get_settings_path()
    global_path = get_global_config_path()
    caller_dir = _get_caller_cwd_path()

    _section("Config File Settings")
    status_suffix = "" if current_path.is_file() else f" {color('(not found)', YELLOW)}"
    print(f"  {color('Active config ', DIM)}: {current_path}{status_suffix}")
    if global_path is not None:
        print(f"  {color('Global pointer', DIM)}: {settings_path} -> {global_path}")
    else:
        print(f"  {color('Global pointer', DIM)}: {settings_path} {color('(not set yet)', DIM)}")
    if env_override := os.getenv("DIRECT_CONFIG"):
        print(f"  {color('Env override  ', DIM)}: DIRECT_CONFIG = {env_override}")
    print(f"  {color('Relative base ', DIM)}: {caller_dir}")

    try:
        raw_input = input(
            f"\n{color('Enter new config path or name', BOLD)} (or 'q' to cancel): "
        ).strip()
    except (KeyboardInterrupt, EOFError):
        print()
        return

    if not raw_input or raw_input.lower() in ("q", "quit", "exit"):
        print("Cancelled.")
        return

    default_filename = current_path.name or DEFAULT_CONFIG_FILENAME
    target_path = resolve_config_input(
        raw_input, base_dir=caller_dir, default_filename=default_filename
    )

    if target_path.resolve() == current_path.resolve():
        try:
            if not target_path.is_file():
                save_paths(manager.list_paths(), config_file=target_path)
            settings_file = set_global_config_path(target_path)
        except OSError as exc:
            _err(f"Could not update config settings: {exc}")
            _pause()
            return
        manager.set_config_path(target_path, paths=manager.list_paths())
        _ok(f"Global config set to '{target_path}'")
        print(f"  {color('Global pointer:', DIM)} {settings_file}")
        _warn_if_env_override()
        _pause()
        return

    current_paths = manager.list_paths()

    if target_path.exists():
        if not target_path.is_file():
            _err(f"'{target_path}' exists and is not a file.")
            _pause()
            return

        action = "l"
        if current_paths:
            try:
                action = (
                    input(
                        f"'{target_path}' already exists. "
                        "[l] Load | [m] Merge current | [o] Overwrite | [q] Cancel [L]: "
                    )
                    .strip()
                    .lower()
                )
            except (KeyboardInterrupt, EOFError):
                print()
                return
            if not action:
                action = "l"

        if action in ("l", "load"):
            ok, err, parsed_paths = validate_config_file(target_path)
            if not ok:
                _err(f"Invalid TOML in '{target_path}': {err}")
                _pause()
                return
            next_paths = parsed_paths
        elif action in ("m", "merge"):
            ok, err, parsed_paths = validate_config_file(target_path)
            if not ok:
                _err(f"Invalid TOML in '{target_path}': {err}")
                _pause()
                return
            next_paths = dict(parsed_paths)
            existing_lower = {k.lower() for k in next_paths}
            for key, val in current_paths.items():
                if key.lower() not in existing_lower:
                    next_paths[key] = val
            try:
                save_paths(next_paths, config_file=target_path)
            except OSError as exc:
                _err(f"Could not write '{target_path}': {exc}")
                _pause()
                return
        elif action in ("o", "overwrite"):
            next_paths = current_paths
            try:
                save_paths(next_paths, config_file=target_path)
            except OSError as exc:
                _err(f"Could not write '{target_path}': {exc}")
                _pause()
                return
        else:
            print("Cancelled.")
            return

        try:
            settings_file = set_global_config_path(target_path)
        except OSError as exc:
            _err(f"Could not save global config pointer: {exc}")
            _pause()
            return

        manager.set_config_path(target_path, paths=next_paths)
        _ok(f"Active config changed to '{target_path}'")
        print(f"  {color('Global pointer:', DIM)} {settings_file}")
        _warn_if_env_override()
        _pause()
        return

    copied_shortcuts = False
    if current_paths:
        try:
            copy_choice = (
                input(
                    f"Copy {len(current_paths)} current shortcut(s) to '{target_path}'? [Y/n]: "
                )
                .strip()
                .lower()
            )
        except (KeyboardInterrupt, EOFError):
            print()
            return
        copied_shortcuts = copy_choice in ("", "y", "yes")

    next_paths = current_paths if copied_shortcuts else {}
    try:
        save_paths(next_paths, config_file=target_path)
        settings_file = set_global_config_path(target_path)
    except OSError as exc:
        _err(f"Could not create config '{target_path}': {exc}")
        _pause()
        return

    manager.set_config_path(target_path, paths=next_paths)
    _ok(f"Active config changed to '{target_path}'")
    print(f"  {color('Global pointer:', DIM)} {settings_file}")

    if copied_shortcuts and current_path.is_file():
        try:
            remove_choice = (
                input(f"Remove old config file '{current_path}'? [y/N]: ")
                .strip()
                .lower()
            )
        except (KeyboardInterrupt, EOFError):
            print()
            return
        if remove_choice in ("y", "yes"):
            try:
                current_path.unlink()
                _ok(f"Removed old config '{current_path}'")
            except OSError as exc:
                _warn(f"Could not remove old config '{current_path}': {exc}")

    _warn_if_env_override()
    _pause()


def do_add(manager: PathManager, indexed: List[Tuple[int, str, str]]) -> None:
    """Interactively add a new shortcut."""
    _section("Add New Shortcut")
    try:
        name = input(f"{color('Shortcut name', BOLD)} (or 'q' to cancel): ").strip()
    except (KeyboardInterrupt, EOFError):
        print()
        return

    if not name or name.lower() in ("q", "quit", "exit"):
        print("Cancelled.")
        return

    existing = find_by_number_or_name(name, indexed)
    if existing:
        key, existing_path = existing
        try:
            confirm = (
                input(f"Shortcut '{key}' already exists ({existing_path}). Overwrite? [y/N]: ")
                .strip()
                .lower()
            )
        except (KeyboardInterrupt, EOFError):
            print()
            return
        if confirm not in ("y", "yes"):
            print("Cancelled.")
            return

    cwd_str = get_caller_cwd()
    try:
        path_input = input(
            f"{color('Directory path', BOLD)} [Enter for current: {cwd_str}]: "
        ).strip()
    except (KeyboardInterrupt, EOFError):
        print()
        return

    cleaned = path_input
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
        cleaned = cleaned[1:-1].strip()
    target_path = str(Path(cleaned).expanduser().resolve()) if cleaned else cwd_str

    manager.set(name, target_path)
    _ok(f"Saved shortcut '{name}' -> '{target_path}'")
    if not Path(target_path).exists():
        _warn(f"Directory '{target_path}' does not currently exist on disk.")

    _pause()


def do_update(
    manager: PathManager,
    indexed: List[Tuple[int, str, str]],
    preselected: Optional[Tuple[str, str]] = None,
) -> None:
    """Interactively update an existing shortcut."""
    if not indexed:
        print(f"\n{color('No shortcuts available to update.', YELLOW)}")
        _pause()
        return

    _section("Update Shortcut")
    if preselected is not None:
        match: Optional[Tuple[str, str]] = preselected
    else:
        try:
            target = input(
                f"{color('Number or shortcut name', BOLD)} (or 'q' to cancel): "
            ).strip()
        except (KeyboardInterrupt, EOFError):
            print()
            return

        if not target or target.lower() in ("q", "quit", "exit"):
            print("Cancelled.")
            return

        match = find_by_number_or_name(target, indexed)
        if not match:
            _err(f"Shortcut '{target}' not found.")
            _pause()
            return

    key, old_path = match
    print(f"  {color('Selected', DIM)}: {color(key, GREEN)} ({old_path})")

    cwd_str = get_caller_cwd()
    try:
        new_path_input = input(
            f"{color('New path', BOLD)} [Enter to keep, '.' for cwd]: "
        ).strip()
    except (KeyboardInterrupt, EOFError):
        print()
        return

    if not new_path_input:
        print("No changes made.")
        return

    cleaned = new_path_input
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
        cleaned = cleaned[1:-1].strip()
    new_path = cwd_str if cleaned == "." else str(Path(cleaned).expanduser().resolve())
    manager.update(key, new_path)
    _ok(f"Updated shortcut '{key}' -> '{new_path}'")
    if not Path(new_path).exists():
        _warn(f"Directory '{new_path}' does not currently exist on disk.")

    _pause()


def do_delete(
    manager: PathManager,
    indexed: List[Tuple[int, str, str]],
    preselected: Optional[Tuple[str, str]] = None,
) -> None:
    """Interactively delete an existing shortcut."""
    if not indexed:
        print(f"\n{color('No shortcuts available to delete.', YELLOW)}")
        _pause()
        return

    _section("Delete Shortcut")
    if preselected is not None:
        match: Optional[Tuple[str, str]] = preselected
    else:
        try:
            target = input(
                f"{color('Number or shortcut name', BOLD)} (or 'q' to cancel): "
            ).strip()
        except (KeyboardInterrupt, EOFError):
            print()
            return

        if not target or target.lower() in ("q", "quit", "exit"):
            print("Cancelled.")
            return

        match = find_by_number_or_name(target, indexed)
        if not match:
            _err(f"Shortcut '{target}' not found.")
            _pause()
            return

    key, old_path = match
    try:
        confirm = (
            input(f"Delete {color(key, GREEN)} ({old_path})? [y/N]: ")
            .strip()
            .lower()
        )
    except (KeyboardInterrupt, EOFError):
        print()
        return

    if confirm in ("y", "yes"):
        manager.remove(key)
        _ok(f"Deleted shortcut '{key}'")
    else:
        print("Deletion cancelled.")

    _pause()


def _read_key_win() -> str:
    """Read a single keypress on Windows using msvcrt."""
    import msvcrt

    ch = msvcrt.getwch()
    if ch in ("\x00", "\xe0"):
        ext = msvcrt.getwch()
        return {
            "H": "UP",
            "P": "DOWN",
            "K": "LEFT",
            "M": "RIGHT",
            "G": "HOME",
            "O": "END",
            "I": "PAGE_UP",
            "Q": "PAGE_DOWN",
            "S": "DELETE",
        }.get(ext, "")
    if ch in ("\r", "\n"):
        return "ENTER"
    if ch == "\x03":
        return "CTRL_C"
    if ch == "\x1b":
        return "ESC"
    if ch in ("\x08", "\x7f"):
        return "BACKSPACE"
    return ch


def _render_tui_frame(
    manager: PathManager,
    indexed: List[Tuple[int, str, str]],
    filtered: List[Tuple[int, str, str]],
    selected: int,
    scroll_offset: int,
    viewport_rows: int,
    query: str,
    filtering: bool,
    status_msg: str,
    first_draw: bool,
) -> None:
    """Render a flicker-free full frame of the arrow-key TUI."""
    g = glyphs()
    width = min(term_width(), 96)
    lines: List[str] = []

    lines.extend(build_header_panel(indexed, manager.config_path))

    if filtering or query:
        cursor = color("_", BOLD + CYAN) if filtering else ""
        prompt = color(f" {g['search']} ", BOLD + CYAN)
        match_count = color(f" ({len(filtered)}/{len(indexed)})", DIM)
        lines.append(f"{prompt}{query}{cursor}{match_count}")
    else:
        lines.append("")

    if not filtered:
        empty_msg = (
            f"  {color(f'(No shortcuts match {query!r})', DIM)}"
            if query
            else f"  {color('(No paths configured - press a to add one)', DIM)}"
        )
        lines.append(empty_msg)
    else:
        key_width = max(len(k) for _, k, _ in filtered)
        num_width = max(2, len(str(len(indexed))))
        max_path_len = max(16, width - num_width - key_width - 10)

        if scroll_offset > 0:
            lines.append(color(f"   {g['up']} {scroll_offset} more above", DIM))

        visible_slice = filtered[scroll_offset : scroll_offset + viewport_rows]
        for offset, (index, key, path_val) in enumerate(visible_slice):
            row_idx = scroll_offset + offset
            exists = path_exists(path_val)
            shown_path = short_path(path_val, max_path_len)
            num_str = str(index).rjust(num_width)
            key_str = key.ljust(key_width)

            if row_idx == selected:
                mark = g["ok"] if exists else g["miss"]
                raw_row = f" {g['ptr']} {num_str}. {key_str} {mark} {g['arrow']} {shown_path} "
                padded = raw_row + " " * max(0, width - len(raw_row))
                lines.append(color(padded, BOLD + REVERSE))
            else:
                dot = status_icon(exists)
                path_styled = shown_path if exists else color(shown_path, DIM)
                lines.append(
                    f"   {color(num_str + '.', DIM)} "
                    f"{color(key_str, GREEN if exists else YELLOW)} "
                    f"{dot} {color(g['arrow'], BRIGHT_BLACK)} {path_styled}"
                )

        remaining = len(filtered) - (scroll_offset + viewport_rows)
        if remaining > 0:
            lines.append(color(f"   {g['down']} {remaining} more below", DIM))

    lines.append("")
    if status_msg:
        lines.append(f" {status_msg}")

    if filtering:
        footer_items = [
            format_keycap(f"{g['up']}{g['down']}", "Move"),
            format_keycap("Enter", "Jump"),
            format_keycap("Esc", "Cancel filter"),
        ]
    else:
        footer_items = [
            format_keycap(f"{g['up']}{g['down']}", "Move"),
            format_keycap("Enter", "Jump"),
            format_keycap("/", "Filter"),
            format_keycap("a", "Add"),
            format_keycap("u", "Edit"),
            format_keycap("d", "Del"),
            format_keycap("c", "Config"),
            format_keycap("o", "Open"),
            format_keycap("r", "Reload"),
            format_keycap("q", "Quit"),
        ]

    # Wrap footer cleanly at terminal width
    current_line = " "
    for item in footer_items:
        sep = "  " if current_line.strip() else ""
        if visible_len(current_line) + len(sep) + visible_len(item) > width and current_line.strip():
            lines.append(current_line)
            current_line = " " + item
        else:
            current_line += sep + item
    if current_line.strip():
        lines.append(current_line)

    prefix = "\033[2J\033[H" if first_draw else "\033[H"
    output = prefix + "".join(f"{line}\033[K\n" for line in lines) + "\033[J"
    sys.stdout.write(output)
    sys.stdout.flush()


def _run_tui(manager: PathManager) -> Optional[str]:
    """Run the interactive arrow-key TUI on Windows terminals."""
    enable_vt_mode()
    selected = 0
    scroll_offset = 0
    query = ""
    filtering = False
    status_msg = ""
    first_draw = True

    hide_cursor()
    try:
        while True:
            indexed = get_indexed_paths(manager.list_paths())
            filtered = filter_indexed(indexed, query)
            viewport_rows = max(4, term_height() - 11)

            if filtered:
                selected = max(0, min(selected, len(filtered) - 1))
                if selected < scroll_offset:
                    scroll_offset = selected
                elif selected >= scroll_offset + viewport_rows:
                    scroll_offset = selected - viewport_rows + 1
                max_scroll = max(0, len(filtered) - viewport_rows)
                scroll_offset = max(0, min(scroll_offset, max_scroll))
            else:
                selected = 0
                scroll_offset = 0

            _render_tui_frame(
                manager=manager,
                indexed=indexed,
                filtered=filtered,
                selected=selected,
                scroll_offset=scroll_offset,
                viewport_rows=viewport_rows,
                query=query,
                filtering=filtering,
                status_msg=status_msg,
                first_draw=first_draw,
            )
            first_draw = False
            status_msg = ""

            key = _read_key_win()
            if key == "CTRL_C":
                return None

            if filtering:
                if key == "ESC":
                    filtering = False
                    query = ""
                    selected = 0
                elif key == "ENTER":
                    if filtered:
                        return filtered[selected][2]
                    filtering = False
                elif key == "BACKSPACE":
                    query = query[:-1]
                    selected = 0
                elif key == "UP" and filtered:
                    selected = (selected - 1) % len(filtered)
                elif key == "DOWN" and filtered:
                    selected = (selected + 1) % len(filtered)
                elif key == "HOME":
                    selected = 0
                elif key == "END" and filtered:
                    selected = len(filtered) - 1
                elif len(key) == 1 and key.isprintable():
                    query += key
                    selected = 0
                continue

            if key in ("q", "Q", "ESC"):
                if query:
                    query = ""
                    selected = 0
                else:
                    return None
            elif key in ("UP", "k") and filtered:
                selected = (selected - 1) % len(filtered)
            elif key in ("DOWN", "j") and filtered:
                selected = (selected + 1) % len(filtered)
            elif key == "HOME":
                selected = 0
            elif key == "END" and filtered:
                selected = len(filtered) - 1
            elif key == "PAGE_UP" and filtered:
                selected = max(0, selected - viewport_rows)
            elif key == "PAGE_DOWN" and filtered:
                selected = min(len(filtered) - 1, selected + viewport_rows)
            elif key == "ENTER":
                if filtered:
                    return filtered[selected][2]
            elif key == "/":
                filtering = True
                selected = 0
            elif key in ("a", "A"):
                show_cursor()
                sys.stdout.write("\033[2J\033[H")
                sys.stdout.flush()
                do_add(manager, indexed)
                hide_cursor()
                first_draw = True
            elif key in ("u", "U"):
                pre = (filtered[selected][1], filtered[selected][2]) if filtered else None
                show_cursor()
                sys.stdout.write("\033[2J\033[H")
                sys.stdout.flush()
                do_update(manager, indexed, preselected=pre)
                hide_cursor()
                first_draw = True
            elif key in ("d", "D", "DELETE"):
                pre = (filtered[selected][1], filtered[selected][2]) if filtered else None
                show_cursor()
                sys.stdout.write("\033[2J\033[H")
                sys.stdout.flush()
                do_delete(manager, indexed, preselected=pre)
                hide_cursor()
                first_draw = True
            elif key in ("c", "C"):
                show_cursor()
                sys.stdout.write("\033[2J\033[H")
                sys.stdout.flush()
                do_config(manager)
                hide_cursor()
                first_draw = True
            elif key in ("o", "O"):
                if filtered:
                    ok, msg = open_directory(filtered[selected][2])
                    g = glyphs()
                    status_msg = (
                        f"{color(g['ok'], GREEN)} {msg}"
                        if ok
                        else f"{color(g['miss'], YELLOW)} {msg}"
                    )
            elif key in ("r", "R"):
                refreshed = manager.reload()
                g = glyphs()
                status_msg = f"{color(g['ok'], GREEN)} Reloaded {len(refreshed)} shortcut(s)"
    finally:
        show_cursor()
        sys.stdout.write("\033[2J\033[H")
        sys.stdout.flush()


def _run_prompt_menu(manager: PathManager) -> Optional[str]:
    """Run the prompt-based interactive CRUD menu loop (non-Windows / fallback)."""
    while True:
        indexed = get_indexed_paths(manager.list_paths())
        print_table(indexed, config_path=manager.config_path)

        count = len(indexed)
        range_hint = f"1-{count}" if count > 1 else ("1" if count == 1 else "")
        select_hint = f"[{range_hint}] Select path | " if range_hint else ""

        print(f"\n{color('Actions:', BOLD)}")
        print(f"  {select_hint}[a] Add | [u] Update | [d] Delete | [c] Config | [o] Open | [q] Quit")

        try:
            choice = input(f"\n{color('Choice', CYAN)}> ").strip()
        except (KeyboardInterrupt, EOFError):
            print()
            return None

        if not choice or choice.lower() in ("q", "quit", "exit"):
            return None

        lowered = choice.lower()
        if lowered in ("a", "add"):
            do_add(manager, indexed)
        elif lowered in ("u", "update", "edit"):
            do_update(manager, indexed)
        elif lowered in ("d", "del", "delete", "rm", "remove"):
            do_delete(manager, indexed)
        elif lowered in ("c", "cfg", "settings"):
            do_config(manager)
        elif lowered in ("o", "open"):
            target_str = input(f"{color('Number or shortcut name to open', BOLD)}: ").strip()
            match = find_by_number_or_name(target_str, indexed)
            if not match:
                _err(f"Shortcut '{target_str}' not found.")
                _pause()
                continue
            ok, msg = open_directory(match[1])
            if ok:
                _ok(msg)
            else:
                _err(msg)
            _pause()
        else:
            match = find_by_number_or_name(choice, indexed)
            if match:
                _, path = match
                return path
            _err(f"'{choice}' is not a valid action or shortcut.")
            _pause()


def interactive_menu(manager: PathManager, script_name: str = "direct") -> Optional[str]:
    """Run the modern interactive TUI (or prompt fallback when not a real Windows TTY).

    Returns:
        Optional[str]: Target directory path if selected by user, or None if exited.
    """
    if os.name == "nt" and sys.stdin.isatty() and sys.stdout.isatty():
        return _run_tui(manager)
    return _run_prompt_menu(manager)
