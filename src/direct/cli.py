"""Command-line interface for Direct with modern flags, JSON output, and TUI."""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional

from direct.colors import (
    BOLD,
    BRIGHT_BLACK,
    CYAN,
    DIM,
    GREEN,
    RED,
    YELLOW,
    color,
    enable_vt_mode,
    format_panel,
    glyphs,
    path_exists,
    set_color_enabled,
    short_path,
    status_icon,
    term_width,
)
from direct.config import (
    get_caller_cwd,
    get_global_config_path,
    get_settings_path,
    resolve_config_input,
    save_paths,
    set_global_config_path,
    validate_config_file,
)
from direct.interactive import interactive_menu, open_directory, setup_config
from direct.manager import PathManager


def _app_version() -> str:
    try:
        from direct import __version__

        return __version__
    except Exception:
        return "0.1.0"


def _configure_console() -> None:
    """Enable VT ANSI processing and UTF-8 output on real Windows consoles."""
    if sys.stdout.isatty():
        enable_vt_mode()
        if os.name == "nt" and hasattr(sys.stdout, "reconfigure"):
            try:
                sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def output_target_path(target_path: str) -> None:
    """Print the resolved path and write to DIRECT_JUMP_FILE if configured by shell."""
    if jump_file := os.getenv("DIRECT_JUMP_FILE"):
        try:
            Path(jump_file).write_text(target_path, encoding="utf-8")
        except Exception:
            pass
    print(target_path)


def display_paths(
    paths: Dict[str, str],
    script_name: str = "direct",
    config_path: Optional[Path] = None,
) -> None:
    """Print the formatted list of available path shortcuts with status summary."""
    g = glyphs()
    print(f"{color('Available paths', BOLD + CYAN)}:")
    if not paths:
        print(f"  {color('(No paths configured)', DIM)}")
        if config_path is not None and not config_path.is_file():
            print(
                f"  {color('Config:', DIM)} {config_path} "
                f"{color('(not found - run direct interactively to create it)', YELLOW)}"
            )
        return

    cols = min(term_width(), 96)
    sorted_items = sorted(paths.items(), key=lambda item: item[0].lower())
    key_width = max(len(key) for key, _ in sorted_items)
    num_width = max(2, len(str(len(sorted_items))))
    max_path_len = max(20, cols - num_width - key_width - 12)

    valid_count = 0
    for index, (key, value) in enumerate(sorted_items, start=1):
        exists = path_exists(value)
        if exists:
            valid_count += 1
        number = color(str(index).rjust(num_width), DIM)
        key_label = color(key.ljust(key_width), GREEN if exists else YELLOW)
        dot = status_icon(exists)
        arrow = color(g["arrow"], BRIGHT_BLACK)
        shown = short_path(value, max_path_len)
        path_text = shown if exists else color(shown, DIM)
        print(f"  {number}. {key_label} {dot} {arrow} {path_text}")

    missing_count = len(sorted_items) - valid_count
    ok_glyph = g["ok"]
    miss_glyph = g["miss"]
    dot_sep = color(g["dot"], BRIGHT_BLACK)
    summary = f"{len(sorted_items)} shortcuts"
    summary += f" {dot_sep} {color(f'{valid_count} {ok_glyph}', GREEN)}"
    if missing_count:
        summary += f" {dot_sep} {color(f'{missing_count} {miss_glyph}', YELLOW)}"

    print()
    print(f"  {summary}")
    if config_path is not None:
        print(f"  {color('Config:', DIM)} {color(str(config_path), DIM)}")
    print(f"  {color('Usage:', DIM)}  {color(f'{script_name} <name>', YELLOW)}  {color('|', BRIGHT_BLACK)}  {color(f'{script_name} --help', DIM)}")


def display_help(script_name: str = "direct") -> None:
    """Print modern styled help text."""
    g = glyphs()
    header = [
        f"{color(g['diamond'], BOLD + CYAN)} {color('Direct', BOLD)}  {color('v' + _app_version(), DIM)}",
        f"  {color('Fast directory navigation & bookmark manager', DIM)}",
    ]
    for line in format_panel(header):
        print(line)

    sections = [
        (
            "Usage",
            [
                (f"{script_name}", "Open interactive TUI menu"),
                (f"{script_name} <name>", "Jump directly to a saved shortcut"),
                (f"{script_name} -- <name>", "Jump to a shortcut whose name starts with '-'"),
            ],
        ),
        (
            "Commands",
            [
                ("-l, --list", "List all shortcuts with existence status"),
                ("--json", "Output shortcuts and config metadata as JSON"),
                ("-a, --add NAME [PATH]", "Add shortcut (defaults to current directory)"),
                ("-u, --update NAME [PATH]", "Update shortcut (defaults to current directory)"),
                ("-r, --remove NAME", "Remove a shortcut (aliases: --rm, --delete)"),
                ("-o, --open [NAME]", "Open shortcut folder (or cwd) in file explorer"),
                ("--config [PATH]", "Show config info, or set/switch global config file"),
                ("--config-path", "Print only the active config file path"),
            ],
        ),
        (
            "Options",
            [
                ("-f, --force", "Allow --add to overwrite an existing shortcut"),
                ("--no-color", "Disable ANSI colors"),
                ("-v, --version", "Show version and exit"),
                ("-h, --help", "Show this help message and exit"),
            ],
        ),
        (
            "Interactive Keys",
            [
                (f"{g['up']}/{g['down']} or j/k", "Move selection (Enter to jump)"),
                ("/", "Live filter by name, path, or number"),
                ("a / u / d", "Add, edit selected, or delete selected"),
                ("c / o / r", "Config settings, open in Explorer, reload file"),
                ("q or Esc", "Quit menu"),
            ],
        ),
    ]

    for title, rows in sections:
        print(f"\n{color(title, BOLD + CYAN)}")
        col_width = max(len(cmd) for cmd, _ in rows)
        for cmd, desc in rows:
            print(f"  {color(cmd.ljust(col_width), GREEN)}  {desc}")

    print(f"\n{color('Global pointer', BOLD + CYAN)}")
    print(f"  {get_settings_path()}")


def _print_error(message: str, hint: Optional[str] = None) -> None:
    g = glyphs()
    label = f"{color(g['miss'], BOLD + RED)} {color('ERROR', BOLD + RED)}"
    if hint:
        print(f"{label}: {message} ({color(hint, YELLOW)})")
    else:
        print(f"{label}: {message}")


def _print_success(message: str) -> None:
    g = glyphs()
    print(f"{color(g['ok'], BOLD + GREEN)} {message}")


class _DirectArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that raises ValueError instead of printing raw stderr usage."""

    def error(self, message: str) -> None:  # type: ignore[override]
        raise ValueError(message)


def _build_parser() -> _DirectArgumentParser:
    parser = _DirectArgumentParser(prog="direct", add_help=False)
    parser.add_argument("-h", "--help", action="store_true")
    parser.add_argument("-v", "--version", action="store_true")
    parser.add_argument("-l", "--list", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--no-color", action="store_true")
    parser.add_argument("-f", "--force", action="store_true")
    parser.add_argument("-a", "--add", nargs="+", metavar="ARG")
    parser.add_argument("-u", "--update", nargs="+", metavar="ARG")
    parser.add_argument("-r", "--remove", "--rm", "--delete", dest="remove", metavar="NAME")
    parser.add_argument("-o", "--open", nargs="?", const="", default=None, metavar="NAME")
    parser.add_argument("--config", nargs="?", const="", default=None, metavar="PATH")
    parser.add_argument("--config-path", action="store_true")
    parser.add_argument("target", nargs="?")
    return parser


def _clean_user_path(raw: str) -> Path:
    cleaned = raw.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
        cleaned = cleaned[1:-1].strip()
    candidate = Path(cleaned).expanduser()
    if not candidate.is_absolute():
        candidate = get_caller_cwd() / candidate
    return candidate.resolve()


def _handle_config_flag(manager: PathManager, raw_value: str) -> int:
    settings_path = get_settings_path()
    global_path = get_global_config_path()
    current_path = manager.config_path

    if not raw_value:
        exists_text = color("ok", GREEN) if current_path.is_file() else color("not found", YELLOW)
        print(f"{color('Active config ', BOLD + CYAN)}: {current_path} ({exists_text})")
        if global_path is not None:
            print(f"{color('Global pointer', BOLD + CYAN)}: {settings_path} -> {global_path}")
        else:
            print(f"{color('Global pointer', BOLD + CYAN)}: {settings_path} {color('(not set yet)', DIM)}")
        if env_override := os.getenv("DIRECT_CONFIG"):
            print(f"{color('Env override  ', YELLOW)}: DIRECT_CONFIG = {env_override}")
        return 0

    target = resolve_config_input(
        raw_value,
        base_dir=get_caller_cwd(),
        default_filename=current_path.name or "path.toml",
    )

    if target.exists():
        if not target.is_file():
            _print_error(f"'{target}' exists and is not a file")
            return 1
        ok, err, parsed = validate_config_file(target)
        if not ok:
            _print_error(f"Invalid TOML in '{target}': {err}")
            return 1
        try:
            set_global_config_path(target)
        except OSError as exc:
            _print_error(f"Could not save global pointer: {exc}")
            return 1
        manager.set_config_path(target, paths=parsed)
        _print_success(f"Active config set to '{target}'")
    else:
        try:
            save_paths(manager.list_paths(), config_file=target)
            set_global_config_path(target)
        except OSError as exc:
            _print_error(f"Could not create config '{target}': {exc}")
            return 1
        manager.set_config_path(target, paths=manager.list_paths())
        _print_success(f"Created and registered config '{target}'")

    print(f"  {color('Global pointer:', DIM)} {settings_path}")
    if env_override := os.getenv("DIRECT_CONFIG"):
        print(
            f"  {color('WARNING', YELLOW)}: DIRECT_CONFIG ('{env_override}') "
            "overrides the global pointer in this session."
        )
    return 0


def run(argv: Optional[List[str]] = None) -> int:
    """Execute the Direct shortcut resolver, CLI commands, and interactive menu.

    Args:
        argv: Command-line arguments. Defaults to sys.argv[1:].

    Returns:
        int: Exit status code (0 for success, 1 for errors).
    """
    if argv is None:
        argv = sys.argv[1:]

    _configure_console()
    set_color_enabled(None)
    script_name = "direct"

    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except ValueError as exc:
        _print_error(str(exc), f"run {script_name} --help for usage")
        return 1

    if args.no_color:
        set_color_enabled(False)

    if args.help:
        display_help(script_name=script_name)
        return 0

    if args.version:
        print(f"{script_name} {_app_version()}")
        return 0

    manager = PathManager()

    if args.config_path:
        print(str(manager.config_path))
        return 0

    if args.config is not None:
        return _handle_config_flag(manager, args.config)

    if args.json:
        payload = {
            "version": _app_version(),
            "config_path": str(manager.config_path),
            "config_exists": manager.config_path.is_file(),
            "settings_path": str(get_settings_path()),
            "global_config_path": (
                str(gp) if (gp := get_global_config_path()) is not None else None
            ),
            "paths": dict(sorted(manager.list_paths().items(), key=lambda i: i[0].lower())),
        }
        print(json.dumps(payload, indent=2))
        return 0

    if args.add is not None:
        if len(args.add) > 2:
            _print_error("--add accepts NAME and optional PATH")
            return 1
        name = args.add[0].strip()
        target_str = str(_clean_user_path(args.add[1])) if len(args.add) == 2 else str(get_caller_cwd())
        try:
            manager.add(name, target_str, overwrite=args.force)
        except ValueError as exc:
            _print_error(str(exc), "use --force to overwrite")
            return 1
        _print_success(f"Saved '{name}' -> '{target_str}'")
        if not Path(target_str).exists():
            print(f"  {color('WARNING', YELLOW)}: directory does not currently exist on disk")
        return 0

    if args.update is not None:
        if len(args.update) > 2:
            _print_error("--update accepts NAME and optional PATH")
            return 1
        name = args.update[0].strip()
        target_str = (
            str(_clean_user_path(args.update[1]))
            if len(args.update) == 2
            else str(get_caller_cwd())
        )
        try:
            manager.update(name, target_str)
        except KeyError as exc:
            _print_error(str(exc).strip("'\""))
            return 1
        _print_success(f"Updated '{name}' -> '{target_str}'")
        if not Path(target_str).exists():
            print(f"  {color('WARNING', YELLOW)}: directory does not currently exist on disk")
        return 0

    if args.remove is not None:
        try:
            old_path = manager.remove(args.remove)
        except KeyError as exc:
            _print_error(str(exc).strip("'\""))
            return 1
        _print_success(f"Removed '{args.remove}' ({old_path})")
        return 0

    if args.open is not None:
        if not args.open:
            target_dir = str(get_caller_cwd())
        else:
            if not manager.config_path.is_file():
                _print_error(
                    f"Config file not found: '{manager.config_path}'",
                    f"run {script_name} with no arguments to create or configure it",
                )
                return 1
            resolved = manager.resolve(args.open)
            if not resolved:
                _print_error(
                    f"'{args.open}' is not a known path",
                    f"run {script_name} --list to view shortcuts",
                )
                return 1
            target_dir = resolved
        ok, msg = open_directory(target_dir)
        if not ok:
            _print_error(msg)
            return 1
        _print_success(msg)
        return 0

    if args.list:
        display_paths(
            manager.list_paths(),
            script_name=script_name,
            config_path=manager.config_path,
        )
        return 0

    # No arguments provided: launch interactive TUI (or list paths if non-interactive)
    if args.target is None:
        if sys.stdin.isatty():
            if not manager.config_path.is_file():
                if not setup_config(manager):
                    return 0
            selected_path = interactive_menu(manager, script_name=script_name)
            if selected_path:
                output_target_path(selected_path)
            return 0
        display_paths(
            manager.list_paths(),
            script_name=script_name,
            config_path=manager.config_path,
        )
        return 0

    if not manager.config_path.is_file():
        _print_error(
            f"Config file not found: '{manager.config_path}'",
            f"run {script_name} with no arguments to create or configure it",
        )
        return 1

    # Resolve shortcut name
    name = args.target.strip().lower()
    target_path = manager.resolve(name)
    if target_path:
        output_target_path(target_path)
        return 0

    _print_error(
        f"'{args.target}' is not a known path",
        f"run {script_name} with no arguments to list available keys",
    )
    return 1


def main() -> None:
    """Entrypoint for console script."""
    sys.exit(run())
