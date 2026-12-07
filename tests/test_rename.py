"""The project used to be called persona: existing installs keep working after the rename."""

import json

import pytest

from veilkeep import cli, config, connect, server


def test_new_env_var_wins_over_deprecated_one(monkeypatch, tmp_path):
    monkeypatch.setenv("PERSONA_DATA_DIR", str(tmp_path / "old"))
    assert config._env(config.ENV_DATA) == str(tmp_path / "old")  # deprecated name still honoured
    monkeypatch.setenv("VEILKEEP_DATA_DIR", str(tmp_path / "new"))
    assert config._env(config.ENV_DATA) == str(tmp_path / "new")


def test_old_default_folders_used_only_when_new_ones_are_missing(tmp_path):
    new, old = tmp_path / "new", tmp_path / "old"
    assert config._default(new, old) == new  # neither exists
    old.mkdir()
    assert config._default(new, old) == old  # only the pre-rename folder exists
    new.mkdir()
    assert config._default(new, old) == new  # new one wins


def test_resolve_reads_a_pre_rename_config(monkeypatch, tmp_path):
    for sub in ("data", "vault"):
        (tmp_path / sub).mkdir()
    legacy = tmp_path / "persona.toml"
    data, vault = config._toml_str(tmp_path / "data"), config._toml_str(tmp_path / "vault")  # escapes Windows paths
    legacy.write_text(f"data_dir = {data}\nvault_dir = {vault}\n", encoding="utf-8")
    monkeypatch.delenv(config.ENV_CONFIG, raising=False)
    monkeypatch.setattr(config, "DEFAULT_CONFIG", tmp_path / "missing.toml")
    monkeypatch.setattr(config, "LEGACY_CONFIG", legacy)
    monkeypatch.setattr(config, "DEFAULT_STATE", tmp_path / "state")
    paths = config.resolve(require_existing=False)
    assert paths.config_file == legacy.resolve()
    assert paths.data_dir == (tmp_path / "data").resolve()


def test_connect_replaces_the_old_registration_but_not_a_foreign_one(tmp_path, monkeypatch):
    desktop = tmp_path / "desktop.json"
    desktop.write_text(
        json.dumps({"mcpServers": {"persona": {"command": "/x/bin/persona-mcp", "args": []}}}), encoding="utf-8"
    )
    monkeypatch.setitem(connect.APPS, "claude-desktop", desktop)
    connect.connect("claude-desktop")
    servers = json.loads(desktop.read_text(encoding="utf-8"))["mcpServers"]
    assert "persona" not in servers and "veilkeep" in servers

    desktop.write_text(json.dumps({"mcpServers": {"persona": {"command": "/other/tool"}}}), encoding="utf-8")
    connect.connect("claude-desktop")
    servers = json.loads(desktop.read_text(encoding="utf-8"))["mcpServers"]
    assert servers["persona"] == {"command": "/other/tool"}  # someone else's server with the same name stays


def test_deprecated_commands_still_run_and_say_so(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.legacy_main(["--help"])
    assert exit_info.value.code == 0
    assert "`persona` is now `veilkeep`" in capsys.readouterr().err
    assert callable(server.legacy_main)
