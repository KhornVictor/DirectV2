"""Configuration loader and saver for Direct path shortcuts."""

import os
import re
import sys
import tomllib
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Default configuration filenames
DEFAULT_CONFIG_FILENAME: str = "path.toml"
SETTINGS_FILENAME: str = "config.toml"

# Fallback default paths if configuration file is not found
DEFAULT_PATHS: Dict[str, str] = {}

_BARE_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def get_caller_cwd() -> Path:
    """Return working directory from DIRECT_CALLER_DIR or fallback to cwd."""
    if caller_dir := os.getenv("DIRECT_CALLER_DIR"):
        return Path(caller_dir).expanduser().resolve()
    return Path.cwd().resolve()


def _escape_toml_basic_string(value: str) -> str:
    """Escape a string for use inside TOML double quotes."""
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\b", "\\b")
        .replace("\t", "\\t")
        .replace("\n", "\\n")
        .replace("\f", "\\f")
        .replace("\r", "\\r")
    )


def _format_toml_value(value: str) -> str:
    """Format a string value as valid TOML (literal single quotes when safe)."""
    if "'" not in value and "\n" not in value and "\r" not in value:
        return f"'{value}'"
    return f'"{_escape_toml_basic_string(value)}"'


def _format_toml_key(key: str) -> str:
    """Format a TOML key, quoting only when required."""
    if _BARE_KEY_RE.match(key):
        return key
    return f'"{_escape_toml_basic_string(key)}"'


def get_settings_path() -> Path:
    """Return the fixed global settings file path (~/.config/direct/config.toml)."""
    return Path.home() / ".config" / "direct" / SETTINGS_FILENAME


def _safe_is_file(path: Path) -> bool:
    """Safely check whether path is a file, returning False on permission/OS errors."""
    try:
        return path.is_file()
    except OSError:
        return False


def get_global_config_path() -> Optional[Path]:
    """Read the globally configured path.toml location from settings, if present."""
    settings_file = get_settings_path()
    if not _safe_is_file(settings_file):
        return None

    try:
        with open(settings_file, "rb") as file:
            data = tomllib.load(file)
    except Exception:
        return None

    raw_path = data.get("config_path")
    if not isinstance(raw_path, str):
        return None

    cleaned = raw_path.strip()
    if not cleaned:
        return None

    candidate = Path(cleaned).expanduser()
    if not candidate.is_absolute():
        return (settings_file.parent / candidate).resolve()
    return candidate.resolve()


def set_global_config_path(config_file: Path) -> Path:
    """Persist the active path.toml location globally for Direct and external tools.

    Args:
        config_file: Target location and filename of the path shortcuts TOML file.

    Returns:
        Path: Path to the updated global settings file.
    """
    target = config_file.expanduser().resolve()
    settings_file = get_settings_path()
    settings_file.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        "# Direct - Global Configuration",
        "# Points Direct and external programs to the active path shortcuts file.",
        "",
        f"config_path = {_format_toml_value(str(target))}",
        "",
    ]
    settings_file.write_text("\n".join(lines), encoding="utf-8")
    return settings_file


def resolve_config_input(
    user_input: str,
    base_dir: Optional[Path] = None,
    default_filename: str = DEFAULT_CONFIG_FILENAME,
) -> Path:
    """Resolve user input for a config file path or directory.

    Relative paths resolve against base_dir (defaults to caller cwd).
    Directories (trailing slash, existing dir, or extensionless non-existent path)
    automatically append default_filename.
    """
    resolved_base = (base_dir if base_dir is not None else get_caller_cwd()).resolve()
    cleaned = user_input.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
        cleaned = cleaned[1:-1].strip()

    if not cleaned:
        return (resolved_base / default_filename).resolve()

    is_dir_hint = cleaned.endswith(("/", "\\")) or cleaned in (".", "..")
    candidate = Path(cleaned).expanduser()
    if not candidate.is_absolute():
        candidate = resolved_base / candidate

    resolved = candidate.resolve()
    if is_dir_hint or resolved.is_dir() or (not resolved.exists() and resolved.suffix == ""):
        return resolved / default_filename
    return resolved


def _get_default_config_path() -> Tuple[List[Path], Path]:
    """Return (existing_candidates, fallback_path) relative to the exe or repo."""
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates = [
            exe_dir / DEFAULT_CONFIG_FILENAME,
            exe_dir.parent / DEFAULT_CONFIG_FILENAME,
        ]
        is_dist_in_repo = (
            (exe_dir.parent / "pyproject.toml").is_file()
            or (exe_dir.parent / "main.py").is_file()
        )
        fallback = (
            exe_dir.parent / DEFAULT_CONFIG_FILENAME
            if is_dist_in_repo
            else exe_dir / DEFAULT_CONFIG_FILENAME
        )
        return candidates, fallback

    repo_config = Path(__file__).resolve().parent.parent.parent / DEFAULT_CONFIG_FILENAME
    return [repo_config], repo_config


def get_config_path() -> Path:
    """Resolve the location of the path.toml configuration file.

    Priority:
    1. DIRECT_CONFIG environment variable (session override)
    2. Global settings file (~/.config/direct/config.toml -> config_path)
    3. Executable directory (or repository root for source / dist builds)
    4. Caller current working directory
    5. Legacy user home configuration directory (~/.config/direct/path.toml)
    """
    if env_path := os.getenv("DIRECT_CONFIG"):
        return Path(env_path).expanduser().resolve()

    if global_path := get_global_config_path():
        return global_path

    app_candidates, fallback = _get_default_config_path()
    search_paths = [
        *app_candidates,
        get_caller_cwd() / DEFAULT_CONFIG_FILENAME,
        Path.home() / ".config" / "direct" / DEFAULT_CONFIG_FILENAME,
    ]
    for candidate in search_paths:
        if _safe_is_file(candidate):
            return candidate

    return fallback


def validate_config_file(config_file: Path) -> Tuple[bool, Optional[str], Dict[str, str]]:
    """Validate and parse a path shortcuts TOML file.

    Returns:
        Tuple of (is_valid, error_message, parsed_paths).
    """
    try:
        with open(config_file, "rb") as file:
            data = tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return False, str(exc), {}

    paths = data.get("paths", {})
    if not isinstance(paths, dict):
        return False, "[paths] must be a TOML table.", {}

    return True, None, {str(k): str(v) for k, v in paths.items()}


def load_paths(config_file: Optional[Path] = None) -> Dict[str, str]:
    """Load path shortcuts from the configuration file.

    Args:
        config_file: Optional explicit configuration file path.

    Returns:
        Dict[str, str]: Mapping of shortcut names to file system paths.
    """
    target = config_file if config_file is not None else get_config_path()
    if not target.is_file():
        return DEFAULT_PATHS.copy()

    ok, _, paths = validate_config_file(target)
    if ok and paths:
        return paths

    return DEFAULT_PATHS.copy()


def save_paths(paths: Dict[str, str], config_file: Optional[Path] = None) -> Path:
    """Save path shortcuts dictionary to the configuration file.

    Args:
        paths: Mapping of shortcut names to file system paths.
        config_file: Optional target configuration file path.

    Returns:
        Path: The path to the saved configuration file.
    """
    if config_file is None:
        config_file = get_config_path()

    config_file.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        "# Direct - Path Shortcuts Configuration",
        "# Use single quotes for Windows paths to avoid backslash escaping issues.",
        "",
        "[paths]",
    ]
    for key, val in sorted(paths.items(), key=lambda item: item[0].lower()):
        lines.append(f"{_format_toml_key(str(key))} = {_format_toml_value(str(val))}")
    lines.append("")

    config_file.write_text("\n".join(lines), encoding="utf-8")
    return config_file