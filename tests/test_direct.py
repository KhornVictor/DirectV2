"""Unit tests for Direct shortcut manager including CRUD and interactive operations."""

import tempfile
from pathlib import Path
import pytest
from direct.colors import color, BOLD
from direct.config import get_config_path, load_paths, save_paths
from direct.manager import PathManager
from direct.interactive import (
    get_indexed_paths,
    find_by_number_or_name,
    interactive_menu,
)
from direct.cli import run


def test_colors_styling():
    formatted = color("test", BOLD)
    assert "test" in formatted


def test_manager_resolution():
    sample_paths = {
        "work": "C:\\Work",
        "home": "C:\\Users\\User",
    }
    manager = PathManager(paths=sample_paths)

    # Exact match
    assert manager.resolve("work") == "C:\\Work"
    # Case insensitive
    assert manager.resolve("WORK") == "C:\\Work"
    assert manager.resolve("  home  ") == "C:\\Users\\User"
    # Not found
    assert manager.resolve("unknown") is None


def test_manager_crud_operations():
    with tempfile.TemporaryDirectory() as tmp_dir:
        config_path = Path(tmp_dir) / "path.toml"
        manager = PathManager(paths={}, config_path=config_path)

        # 1. Add
        manager.add("test_key", "C:\\TestDir")
        assert manager.resolve("test_key") == "C:\\TestDir"
        assert manager.exists("TEST_KEY") is True

        # Prevent duplicate add without overwrite
        with pytest.raises(ValueError):
            manager.add("test_key", "C:\\DifferentDir")

        # 2. Update
        manager.update("TEST_KEY", "C:\\UpdatedDir")
        assert manager.resolve("test_key") == "C:\\UpdatedDir"

        # Update non-existent raises KeyError
        with pytest.raises(KeyError):
            manager.update("non_existent", "C:\\Path")

        # 3. Set (create or update)
        manager.set("new_key", "C:\\NewDir")
        assert manager.resolve("new_key") == "C:\\NewDir"
        manager.set("test_key", "C:\\OverwrittenDir")
        assert manager.resolve("test_key") == "C:\\OverwrittenDir"

        # 4. Remove
        old = manager.remove("test_key")
        assert old == "C:\\OverwrittenDir"
        assert manager.resolve("test_key") is None

        # Remove non-existent raises KeyError
        with pytest.raises(KeyError):
            manager.remove("test_key")


def test_config_save_and_reload():
    with tempfile.TemporaryDirectory() as tmp_dir:
        config_path = Path(tmp_dir) / "path.toml"
        paths_to_save = {
            "alpha": "C:\\Alpha\\Dir",
            "beta": "C:\\Beta\\Dir",
        }
        save_paths(paths_to_save, config_file=config_path)

        assert config_path.is_file()
        content = config_path.read_text(encoding="utf-8")
        assert "[paths]" in content
        assert "alpha = 'C:\\Alpha\\Dir'" in content

        import os
        os.environ["DIRECT_CONFIG"] = str(config_path)
        try:
            loaded_custom = load_paths()
            assert loaded_custom["alpha"] == "C:\\Alpha\\Dir"
            assert loaded_custom["beta"] == "C:\\Beta\\Dir"
        finally:
            del os.environ["DIRECT_CONFIG"]


def test_cli_resolve_path(monkeypatch, capsys):
    with tempfile.TemporaryDirectory() as tmp_dir:
        config_path = Path(tmp_dir) / "path.toml"
        save_paths({"my_app": "C:\\Apps\\MyApp"}, config_file=config_path)
        monkeypatch.setenv("DIRECT_CONFIG", str(config_path))

        # Jump file support
        jump_file = Path(tmp_dir) / "jump.txt"
        monkeypatch.setenv("DIRECT_JUMP_FILE", str(jump_file))

        # Known path resolves successfully
        exit_code = run(["my_app"])
        assert exit_code == 0
        captured = capsys.readouterr()
        assert "C:\\Apps\\MyApp" in captured.out
        assert jump_file.read_text(encoding="utf-8") == "C:\\Apps\\MyApp"

        # Case-insensitive resolve
        exit_code = run(["MY_APP"])
        assert exit_code == 0

        # Unknown path returns error
        exit_code = run(["unknown_app"])
        assert exit_code == 1
        captured = capsys.readouterr()
        assert "ERROR" in captured.out


def test_cli_no_args_non_interactive(monkeypatch, capsys):
    with tempfile.TemporaryDirectory() as tmp_dir:
        config_path = Path(tmp_dir) / "path.toml"
        save_paths({"tool": "C:\\Tool"}, config_file=config_path)
        monkeypatch.setenv("DIRECT_CONFIG", str(config_path))

        # Simulate non-TTY (piped / scripted)
        monkeypatch.setattr("sys.stdin.isatty", lambda: False)

        exit_code = run([])
        assert exit_code == 0
        captured = capsys.readouterr()
        assert "Available paths" in captured.out
        assert "tool" in captured.out
        assert "C:\\Tool" in captured.out



def test_interactive_helpers():
    sample_paths = {
        "zeta": "C:\\Zeta",
        "alpha": "C:\\Alpha",
    }
    indexed = get_indexed_paths(sample_paths)
    assert indexed[0][1] == "alpha"
    assert indexed[1][1] == "zeta"

    # Match by number
    match_num = find_by_number_or_name("1", indexed)
    assert match_num == ("alpha", "C:\\Alpha")

    # Match by name (case-insensitive)
    match_name = find_by_number_or_name("ZETA", indexed)
    assert match_name == ("zeta", "C:\\Zeta")

    assert find_by_number_or_name("99", indexed) is None
    assert find_by_number_or_name("", indexed) is None


def test_interactive_menu_selection(monkeypatch):
    sample_paths = {"test": "C:\\TestPath"}
    manager = PathManager(paths=sample_paths)

    # Simulate entering "1" to select first item
    inputs = iter(["1"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    selected = interactive_menu(manager)
    assert selected == "C:\\TestPath"


def test_interactive_menu_add_update_delete(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp_dir:
        config_path = Path(tmp_dir) / "path.toml"
        manager = PathManager(paths={}, config_path=config_path)

        # 1. Add shortcut 'proj' -> 'C:\MyProj'
        # Choice: 'a' -> name: 'proj' -> path: 'C:\MyProj' -> Enter continue -> 'q' quit
        add_inputs = iter(["a", "proj", "C:\\MyProj", "", "q"])
        monkeypatch.setattr("builtins.input", lambda prompt="": next(add_inputs))
        interactive_menu(manager)
        assert manager.resolve("proj") == "C:\\MyProj"

        # 2. Update shortcut 'proj' -> 'C:\MyProjV2'
        # Choice: 'u' -> target: '1' -> new_path: 'C:\MyProjV2' -> Enter continue -> 'q' quit
        update_inputs = iter(["u", "1", "C:\\MyProjV2", "", "q"])
        monkeypatch.setattr("builtins.input", lambda prompt="": next(update_inputs))
        interactive_menu(manager)
        assert manager.resolve("proj") == "C:\\MyProjV2"

        # 3. Delete shortcut 'proj'
        # Choice: 'd' -> target: '1' -> confirm: 'y' -> Enter continue -> 'q' quit
        delete_inputs = iter(["d", "1", "y", "", "q"])
        monkeypatch.setattr("builtins.input", lambda prompt="": next(delete_inputs))
        interactive_menu(manager)
        assert manager.resolve("proj") is None


def test_config_path_frozen_exe(tmp_path, monkeypatch):
    root = tmp_path
    dist_dir = root / "dist"
    other_cwd = root / "other"
    dist_dir.mkdir()
    other_cwd.mkdir()

    (root / "pyproject.toml").write_text("[project]\nname = 'direct'\n", encoding="utf-8")
    repo_cfg = root / "path.toml"
    repo_cfg.write_text("[paths]\n", encoding="utf-8")

    monkeypatch.delenv("DIRECT_CONFIG", raising=False)
    monkeypatch.chdir(other_cwd)
    monkeypatch.setattr("sys.frozen", True, raising=False)
    monkeypatch.setattr("sys.executable", str(dist_dir / "direct.exe"))

    assert get_config_path() == repo_cfg.resolve()

    # When repo path.toml does not exist yet, fallback targets repo root next to pyproject.toml
    repo_cfg.unlink()
    assert get_config_path() == repo_cfg.resolve()

    # Standalone exe outside repo falls back to exe directory
    standalone_dir = root / "outside" / "standalone"
    standalone_dir.mkdir(parents=True)
    monkeypatch.setattr("sys.executable", str(standalone_dir / "direct.exe"))
    assert get_config_path() == (standalone_dir / "path.toml").resolve()
