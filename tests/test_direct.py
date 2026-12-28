"""Unit tests for Direct shortcut manager including CRUD and interactive operations."""

import tempfile
from pathlib import Path
import pytest
from direct.colors import color, BOLD, short_path, strip_ansi, visible_len
from direct.config import (
    get_config_path,
    get_global_config_path,
    get_settings_path,
    load_paths,
    resolve_config_input,
    save_paths,
    set_global_config_path,
)
from direct.manager import PathManager
from direct.interactive import (
    filter_indexed,
    get_indexed_paths,
    find_by_number_or_name,
    interactive_menu,
    setup_config,
)
from direct.cli import run


def _isolate_home(monkeypatch, home_dir: Path) -> None:
    """Redirect Path.home() to a temporary directory for test isolation."""
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home_dir))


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


def test_interactive_menu_selection(tmp_path, monkeypatch):
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _isolate_home(monkeypatch, fake_home)
    monkeypatch.delenv("DIRECT_CONFIG", raising=False)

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
    fake_home = root / "home"
    dist_dir = root / "dist"
    other_cwd = root / "other"
    fake_home.mkdir()
    dist_dir.mkdir()
    other_cwd.mkdir()

    _isolate_home(monkeypatch, fake_home)

    (root / "pyproject.toml").write_text("[project]\nname = 'direct'\n", encoding="utf-8")
    repo_cfg = root / "path.toml"
    repo_cfg.write_text("[paths]\n", encoding="utf-8")

    monkeypatch.delenv("DIRECT_CONFIG", raising=False)
    monkeypatch.delenv("DIRECT_CALLER_DIR", raising=False)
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


def test_global_config_pointer_and_priority(tmp_path, monkeypatch):
    fake_home = tmp_path / "home"
    repo_dir = tmp_path / "repo"
    shared_dir = tmp_path / "shared"
    caller_dir = tmp_path / "caller"
    for d in (fake_home, repo_dir, shared_dir, caller_dir):
        d.mkdir()

    _isolate_home(monkeypatch, fake_home)
    monkeypatch.delenv("DIRECT_CONFIG", raising=False)
    monkeypatch.setenv("DIRECT_CALLER_DIR", str(caller_dir))

    # Persist global pointer with custom filename and apostrophe path edge case
    custom_dir = shared_dir / "O'Brien's Config"
    custom_dir.mkdir()
    custom_cfg = custom_dir / "bookmarks.toml"
    save_paths({"docs": "C:\\O'Brien\\Docs", "key with space": "C:\\My Space"}, config_file=custom_cfg)

    settings_file = set_global_config_path(custom_cfg)
    assert settings_file == get_settings_path()
    assert get_global_config_path() == custom_cfg.resolve()
    assert get_config_path() == custom_cfg.resolve()

    # Verify manager loads from explicit config_path and global pointer
    loaded = load_paths()
    assert loaded["docs"] == "C:\\O'Brien\\Docs"
    assert loaded["key with space"] == "C:\\My Space"

    manager = PathManager(config_path=custom_cfg)
    assert manager.resolve("docs") == "C:\\O'Brien\\Docs"

    # Relative config_path inside settings.toml resolves relative to settings directory
    settings_file.write_text("config_path = 'relative/paths.toml'\n", encoding="utf-8")
    assert get_global_config_path() == (settings_file.parent / "relative" / "paths.toml").resolve()

    # DIRECT_CONFIG env override takes precedence over global pointer
    override_cfg = tmp_path / "override.toml"
    monkeypatch.setenv("DIRECT_CONFIG", str(override_cfg))
    assert get_config_path() == override_cfg.resolve()


def test_global_config_missing_target_is_preserved(tmp_path, monkeypatch):
    fake_home = tmp_path / "home"
    caller_dir = tmp_path / "caller"
    fake_home.mkdir()
    caller_dir.mkdir()

    _isolate_home(monkeypatch, fake_home)
    monkeypatch.delenv("DIRECT_CONFIG", raising=False)
    monkeypatch.setenv("DIRECT_CALLER_DIR", str(caller_dir))

    # Even if a path.toml exists in caller dir, a missing global target stays selected
    (caller_dir / "path.toml").write_text("[paths]\nlocal = 'C:\\Local'\n", encoding="utf-8")
    missing_global = tmp_path / "moved" / "my_paths.toml"
    set_global_config_path(missing_global)

    assert get_config_path() == missing_global.resolve()


def test_resolve_config_input(tmp_path):
    base_dir = tmp_path / "work"
    existing_dir = tmp_path / "existing_dir"
    base_dir.mkdir()
    existing_dir.mkdir()

    assert resolve_config_input("", base_dir=base_dir) == (base_dir / "path.toml").resolve()
    assert resolve_config_input("./", base_dir=base_dir) == (base_dir / "path.toml").resolve()
    assert resolve_config_input(".", base_dir=base_dir) == (base_dir / "path.toml").resolve()
    assert resolve_config_input("custom.toml", base_dir=base_dir) == (base_dir / "custom.toml").resolve()
    assert resolve_config_input("sub/my.toml", base_dir=base_dir) == (base_dir / "sub" / "my.toml").resolve()
    assert resolve_config_input("new_dir", base_dir=base_dir) == (base_dir / "new_dir" / "path.toml").resolve()
    assert (
        resolve_config_input(str(existing_dir), base_dir=base_dir, default_filename="links.toml")
        == (existing_dir / "links.toml").resolve()
    )
    quoted = f'"{existing_dir / "quoted name.toml"}"'
    assert resolve_config_input(quoted, base_dir=base_dir) == (existing_dir / "quoted name.toml").resolve()


def test_cli_setup_missing_config_default_and_cancel(tmp_path, monkeypatch):
    fake_home = tmp_path / "home"
    caller_dir = tmp_path / "caller"
    fake_home.mkdir()
    caller_dir.mkdir()

    _isolate_home(monkeypatch, fake_home)
    monkeypatch.setenv("DIRECT_CALLER_DIR", str(caller_dir))
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)

    # Point DIRECT_CONFIG to a missing file to simulate missing config on any repo state
    missing_cfg = tmp_path / "nonexistent.toml"
    monkeypatch.setenv("DIRECT_CONFIG", str(missing_cfg))

    # Cancel setup exits cleanly without creating files
    cancel_inputs = iter(["q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(cancel_inputs))
    assert run([]) == 0
    assert not (caller_dir / "path.toml").exists()
    assert not get_settings_path().exists()

    # Pressing Enter creates default ./path.toml in caller_dir and registers global pointer
    create_inputs = iter(["", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(create_inputs))
    assert run([]) == 0

    expected = (caller_dir / "path.toml").resolve()
    assert expected.is_file()
    assert "[paths]" in expected.read_text(encoding="utf-8")
    assert get_global_config_path() == expected

    # Non-TTY jump when configured file is missing returns 1 with helpful message
    monkeypatch.setenv("DIRECT_CONFIG", str(tmp_path / "still_missing.toml"))
    assert run(["anything"]) == 1


def test_setup_config_rejects_invalid_toml_then_creates_custom(tmp_path, monkeypatch, capsys):
    fake_home = tmp_path / "home"
    caller_dir = tmp_path / "caller"
    fake_home.mkdir()
    caller_dir.mkdir()

    _isolate_home(monkeypatch, fake_home)
    monkeypatch.delenv("DIRECT_CONFIG", raising=False)
    monkeypatch.setenv("DIRECT_CALLER_DIR", str(caller_dir))

    bad_file = tmp_path / "broken.toml"
    bad_file.write_text("[paths\nbroken", encoding="utf-8")

    custom_file = tmp_path / "configs" / "my_links.toml"
    manager = PathManager(paths={}, config_path=tmp_path / "missing.toml")

    inputs = iter([str(bad_file), str(custom_file)])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    assert setup_config(manager) is True
    captured = capsys.readouterr()
    assert "Invalid TOML" in captured.out
    assert custom_file.is_file()
    assert manager.config_path == custom_file.resolve()
    assert get_global_config_path() == custom_file.resolve()


def test_interactive_menu_config_relocate_rename_and_merge(tmp_path, monkeypatch):
    fake_home = tmp_path / "home"
    caller_dir = tmp_path / "caller"
    fake_home.mkdir()
    caller_dir.mkdir()

    _isolate_home(monkeypatch, fake_home)
    monkeypatch.delenv("DIRECT_CONFIG", raising=False)
    monkeypatch.setenv("DIRECT_CALLER_DIR", str(caller_dir))

    initial_cfg = tmp_path / "initial" / "path.toml"
    save_paths({"proj": "C:\\Proj"}, config_file=initial_cfg)
    manager = PathManager(config_path=initial_cfg)

    # 1. Move & rename with copy + remove old file
    renamed_cfg = tmp_path / "shared" / "bookmarks.toml"
    move_inputs = iter(["c", str(renamed_cfg), "y", "y", "", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(move_inputs))
    interactive_menu(manager)

    assert not initial_cfg.exists()
    assert renamed_cfg.is_file()
    assert manager.config_path == renamed_cfg.resolve()
    assert manager.resolve("proj") == "C:\\Proj"
    assert get_global_config_path() == renamed_cfg.resolve()

    # 2. Switch to an existing config and merge
    other_cfg = tmp_path / "other" / "team.toml"
    save_paths({"team": "C:\\Team", "proj": "C:\\TeamProj"}, config_file=other_cfg)
    manager.set("local_only", "C:\\LocalOnly")

    merge_inputs = iter(["c", str(other_cfg), "m", "", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(merge_inputs))
    interactive_menu(manager)

    assert manager.config_path == other_cfg.resolve()
    assert manager.resolve("team") == "C:\\Team"
    assert manager.resolve("proj") == "C:\\TeamProj"
    assert manager.resolve("local_only") == "C:\\LocalOnly"
    assert get_global_config_path() == other_cfg.resolve()

    # 3. Shortcut literally named 'config' still selects shortcut instead of opening Config menu
    manager.set("config", "C:\\DotConfig")
    select_config_key = iter(["config"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(select_config_key))
    assert interactive_menu(manager) == "C:\\DotConfig"


def test_cli_non_interactive_missing_config_shows_hint(tmp_path, monkeypatch, capsys):
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _isolate_home(monkeypatch, fake_home)

    missing_cfg = tmp_path / "missing.toml"
    monkeypatch.setenv("DIRECT_CONFIG", str(missing_cfg))
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)

    assert run([]) == 0
    captured = capsys.readouterr()
    assert "No paths configured" in captured.out
    assert "not found" in captured.out


def test_modern_colors_helpers():
    styled = "\033[1;36mDirect\033[0m"
    assert strip_ansi(styled) == "Direct"
    assert visible_len(styled) == 6

    long_path = "C:\\Users\\Example\\Very\\Deeply\\Nested\\Project\\Directory"
    truncated = short_path(long_path, 28)
    assert len(truncated) <= 28
    assert truncated.startswith("C:\\")
    assert truncated.endswith("Directory")


def test_filter_indexed_ranking():
    indexed = get_indexed_paths(
        {
            "alpha": "C:\\Alpha",
            "my_tool": "C:\\Tools\\MyTool",
            "docs": "C:\\Work\\tool_docs",
            "tool": "C:\\Tool",
        }
    )
    # Exact numeric match
    assert filter_indexed(indexed, "1")[0][1] == "alpha"
    # Key prefix ranked ahead of key substring ahead of path match
    results = [key for _, key, _ in filter_indexed(indexed, "tool")]
    assert results == ["tool", "my_tool", "docs"]
    # Empty query returns all
    assert len(filter_indexed(indexed, "")) == 4


def test_cli_modern_flags_help_version_list_json(tmp_path, monkeypatch, capsys):
    import json

    fake_home = tmp_path / "home"
    existing_dir = tmp_path / "real_dir"
    fake_home.mkdir()
    existing_dir.mkdir()
    _isolate_home(monkeypatch, fake_home)

    cfg = tmp_path / "path.toml"
    save_paths({"live": str(existing_dir), "gone": str(tmp_path / "missing_dir")}, config_file=cfg)
    monkeypatch.setenv("DIRECT_CONFIG", str(cfg))

    assert run(["--help"]) == 0
    help_out = capsys.readouterr().out
    assert "Usage" in help_out
    assert "--json" in help_out
    assert "Interactive Keys" in help_out

    assert run(["--version"]) == 0
    assert "direct " in capsys.readouterr().out

    assert run(["--list"]) == 0
    list_out = capsys.readouterr().out
    assert "2 shortcuts" in list_out
    assert "live" in list_out
    assert "gone" in list_out

    assert run(["--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["config_path"] == str(cfg.resolve())
    assert payload["config_exists"] is True
    assert payload["paths"]["live"] == str(existing_dir)

    assert run(["--config-path"]) == 0
    assert capsys.readouterr().out.strip() == str(cfg.resolve())

    # Invalid flag returns 1 with clean error
    assert run(["--unknown-flag"]) == 1
    assert "ERROR" in capsys.readouterr().out


def test_cli_crud_and_config_flags(tmp_path, monkeypatch, capsys):
    fake_home = tmp_path / "home"
    caller_dir = tmp_path / "caller"
    project_dir = tmp_path / "project"
    for d in (fake_home, caller_dir, project_dir):
        d.mkdir()

    _isolate_home(monkeypatch, fake_home)
    monkeypatch.delenv("DIRECT_CONFIG", raising=False)
    monkeypatch.setenv("DIRECT_CALLER_DIR", str(caller_dir))

    custom_cfg = tmp_path / "global" / "bookmarks.toml"
    assert run(["--config", str(custom_cfg)]) == 0
    assert custom_cfg.is_file()
    assert get_global_config_path() == custom_cfg.resolve()
    capsys.readouterr()

    # Show config info
    assert run(["--config"]) == 0
    assert str(custom_cfg.resolve()) in capsys.readouterr().out

    # Add with explicit path, duplicate rejected, --force overwrites
    assert run(["--add", "proj", str(project_dir)]) == 0
    assert run(["--add", "proj", str(caller_dir)]) == 1
    assert run(["--add", "proj", str(caller_dir), "--force"]) == 0
    capsys.readouterr()

    # Update defaults to caller_dir or explicit path
    assert run(["--update", "proj", str(project_dir)]) == 0
    assert run(["proj"]) == 0
    assert str(project_dir.resolve()) in capsys.readouterr().out

    # Remove
    assert run(["--remove", "proj"]) == 0
    assert run(["--remove", "proj"]) == 1

    # Bookmark literally named 'list' or 'config' still jumps normally
    assert run(["--add", "list", str(project_dir)]) == 0
    assert run(["--add", "config", str(caller_dir)]) == 0
    capsys.readouterr()
    assert run(["list"]) == 0
    assert str(project_dir.resolve()) in capsys.readouterr().out
    assert run(["config"]) == 0
    assert str(caller_dir.resolve()) in capsys.readouterr().out


def test_cli_no_color_flag(tmp_path, monkeypatch, capsys):
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    _isolate_home(monkeypatch, fake_home)

    cfg = tmp_path / "path.toml"
    save_paths({"alpha": str(tmp_path)}, config_file=cfg)
    monkeypatch.setenv("DIRECT_CONFIG", str(cfg))
    monkeypatch.setenv("FORCE_COLOR", "1")

    assert run(["--no-color", "--list"]) == 0
    out = capsys.readouterr().out
    assert "\033[" not in out
    assert "alpha" in out
