"""Direct - Fast directory navigation and path shortcut manager."""

__version__ = "0.1.0"

from direct.colors import color
from direct.config import (
    get_config_path,
    get_global_config_path,
    get_settings_path,
    load_paths,
    resolve_config_input,
    save_paths,
    set_global_config_path,
)
from direct.interactive import interactive_menu, setup_config
from direct.manager import PathManager

__all__ = [
    "PathManager",
    "color",
    "get_config_path",
    "get_global_config_path",
    "get_settings_path",
    "interactive_menu",
    "load_paths",
    "resolve_config_input",
    "save_paths",
    "set_global_config_path",
    "setup_config",
    "__version__",
]
