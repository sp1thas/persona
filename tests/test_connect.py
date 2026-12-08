"""`veilkeep connect`: JSON and TOML edits, backups, legacy entries, Claude Code registration."""

from __future__ import annotations

import json
import subprocess
import tomllib
from pathlib import PurePath

import pytest

from veilkeep import connect


@pytest.fixture
def targets(tmp_path, monkeypatch):
    desktop = tmp_path / "claude" / "claude_desktop_config.json"
    cursor = tmp_path / "cursor" / "mcp.json"
    codex = tmp_path / "codex" / "config.toml"
    monkeypatch.setitem(connect.APPS, "claude-desktop", desktop)
    monkeypatch.setitem(connect.APPS, "cursor", cursor)
    monkeypatch.setitem(connect.APPS, "codex", codex)
    return {"claude-desktop": desktop, "cursor": cursor, "codex": codex}


def test_unknown_app_is_rejected():
    with pytest.raises(ValueError, match="unknown app"):
        connect.connect("notepad")


def test_json_creates_the_file(targets):
    message = connect.connect("cursor")
    config = json.loads(targets["cursor"].read_text())
    assert PurePath(config["mcpServers"]["veilkeep"]["command"]).stem.lower() == "veilkeep-mcp"
    assert "personal mode" in message
    assert not targets["cursor"].with_name("mcp.json.bak").exists()  # nothing to back up yet


def test_json_keeps_other_servers_and_writes_a_backup(targets):
    path = targets["cursor"]
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}))
    connect.connect("cursor")
    config = json.loads(path.read_text())
    assert config["mcpServers"]["other"] == {"command": "x"}
    assert config["theme"] == "dark"
    assert json.loads(path.with_name("mcp.json.bak").read_text())["mcpServers"] == {"other": {"command": "x"}}


def test_json_handles_an_empty_file(targets):
    path = targets["cursor"]
    path.parent.mkdir(parents=True)
    path.write_text("  \n")
    connect.connect("cursor")
    assert "veilkeep" in json.loads(path.read_text())["mcpServers"]


def test_json_replaces_the_pre_rename_entry_only_when_it_is_ours(targets):
    path = targets["cursor"]
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"mcpServers": {"persona": {"command": "/x/persona-mcp"}}}))
    connect.connect("cursor")
    assert "persona" not in json.loads(path.read_text())["mcpServers"]
    path.write_text(json.dumps({"mcpServers": {"persona": {"command": "/x/something-else"}}}))
    connect.connect("cursor")
    assert "persona" in json.loads(path.read_text())["mcpServers"]


def test_dry_run_changes_nothing(targets):
    message = connect.connect("cursor", dry_run=True)
    assert message.startswith("Would write")
    assert not targets["cursor"].exists()


def test_work_mode_registers_the_work_command(targets):
    message = connect.connect("cursor", work=True)
    command = json.loads(targets["cursor"].read_text())["mcpServers"]["veilkeep"]["command"]
    assert PurePath(command).stem.lower() == "veilkeep-work-mcp"
    assert "work mode" in message


def test_codex_appends_a_block(targets):
    connect.connect("codex")
    text = targets["codex"].read_text()
    assert text.count("[mcp_servers.veilkeep]") == 1
    assert 'args = []' in text


def test_codex_replaces_only_its_own_block_and_is_idempotent(targets):
    path = targets["codex"]
    path.parent.mkdir(parents=True)
    path.write_text(
        'model = "x"\n\n[mcp_servers.other]\ncommand = "o"\n\n'
        '[mcp_servers.veilkeep]\ncommand = "/old/veilkeep-mcp"\nargs = ["--work"]\n\n'
        '[mcp_servers.persona]\ncommand = "/old/persona-mcp"\n\n[tools]\nweb = true\n'
    )
    connect.connect("codex")
    connect.connect("codex")
    text = path.read_text()
    assert text.count("[mcp_servers.veilkeep]") == 1
    assert "/old/" not in text and "[mcp_servers.persona]" not in text
    assert '[mcp_servers.other]\ncommand = "o"' in text
    assert "[tools]\nweb = true" in text and 'model = "x"' in text
    assert path.with_name("config.toml.bak").exists()


def test_claude_code_dry_run_prints_the_command():
    message = connect.connect("claude-code", dry_run=True)
    assert message.startswith("Would run: claude mcp add veilkeep -s user --")


def test_claude_code_needs_the_claude_cli(monkeypatch):
    monkeypatch.setattr(connect.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="isn't on your PATH"):
        connect.connect("claude-code")


def test_claude_code_registers_and_reports_failures(monkeypatch):
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        failing = "add" in args and fail["on"]
        return subprocess.CompletedProcess(args, 1 if failing else 0, "", "boom" if failing else "")

    fail = {"on": False}
    monkeypatch.setattr(connect.shutil, "which", lambda name: "/usr/bin/claude")
    monkeypatch.setattr(connect.subprocess, "run", fake_run)
    assert "Registered with Claude Code" in connect.connect("claude-code")
    removed = [c[3] for c in calls if c[:3] == ["claude", "mcp", "remove"]]
    assert removed == ["veilkeep", "persona"]  # the pre-rename entry goes too
    fail["on"] = True
    with pytest.raises(RuntimeError, match="boom"):
        connect.connect("claude-code")


# --- what gets registered, per install shape --------------------------------------------


def _install(monkeypatch, tmp_path, prefix: str, *, which: dict | None = None, cache: str = "cache/uv"):
    """Pretend the CLI runs from `prefix`, with uv's cache at `cache` (both under tmp_path)."""
    root = tmp_path / prefix
    bindir = root / ("Scripts" if connect.sys.platform == "win32" else "bin")
    bindir.mkdir(parents=True, exist_ok=True)
    for name in ("python", "veilkeep-mcp", "veilkeep-work-mcp"):
        (bindir / name).write_text("", encoding="utf-8")
    monkeypatch.setattr(connect.sys, "prefix", str(root))
    monkeypatch.setattr(connect.sys, "executable", str(bindir / "python"))
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / cache))
    found = which or {}
    monkeypatch.setattr(connect.shutil, "which", lambda name: found.get(name))
    return bindir


def test_editable_or_venv_install_registers_the_absolute_path(tmp_path, monkeypatch):
    bindir = _install(monkeypatch, tmp_path, "checkout/.venv")
    assert not connect.is_ephemeral_install()
    assert connect.server_invocation() == (str(bindir / "veilkeep-mcp"), [])
    assert connect.server_invocation(work=True) == (str(bindir / "veilkeep-work-mcp"), [])


def test_tool_install_registers_the_absolute_path(tmp_path, monkeypatch):
    bindir = _install(monkeypatch, tmp_path, "share/uv/tools/veilkeep", which={"uvx": "/usr/bin/uvx"})
    assert not connect.is_ephemeral_install()
    assert connect.server_command() == [str(bindir / "veilkeep-mcp")]


def test_uvx_install_registers_uvx_not_the_cache_path(tmp_path, monkeypatch):
    _install(monkeypatch, tmp_path, "cache/uv/archive-v0/abc123", which={"uvx": "/opt/bin/uvx"})
    assert connect.is_ephemeral_install()
    assert connect.server_invocation() == ("/opt/bin/uvx", ["--from", "veilkeep", "veilkeep-mcp"])
    assert connect.server_command(work=True) == ["/opt/bin/uvx", "--from", "veilkeep", "veilkeep-work-mcp"]


def test_uvx_install_is_detected_even_with_a_moved_cache(tmp_path, monkeypatch):
    # UV_CACHE_DIR points elsewhere, but the environment has uv's cache layout.
    _install(monkeypatch, tmp_path, "elsewhere/archive-v0/abc123", cache="other-cache")
    assert connect.is_ephemeral_install()
    assert connect.server_invocation() == ("uvx", ["--from", "veilkeep", "veilkeep-mcp"])  # uvx not found: bare name


def test_uv_cache_dir_defaults(monkeypatch, tmp_path):
    monkeypatch.delenv("UV_CACHE_DIR", raising=False)
    monkeypatch.setattr(connect.sys, "platform", "linux")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert connect._uv_cache_dir() == tmp_path / "xdg" / "uv"
    monkeypatch.setattr(connect.sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert connect._uv_cache_dir() == tmp_path / "local" / "uv" / "cache"


def test_missing_sibling_falls_back_to_path_lookup(tmp_path, monkeypatch):
    monkeypatch.setattr(connect.sys, "prefix", str(tmp_path / "py"))
    monkeypatch.setattr(connect.sys, "executable", str(tmp_path / "py" / "bin" / "python"))
    monkeypatch.setenv("UV_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(connect.shutil, "which", lambda name: f"/usr/local/bin/{name}")
    assert connect.server_invocation() == ("/usr/local/bin/veilkeep-mcp", [])
    monkeypatch.setattr(connect.shutil, "which", lambda name: None)
    assert connect.server_invocation() == ("veilkeep-mcp", [])


def test_uvx_registration_in_each_config_format(targets, tmp_path, monkeypatch):
    _install(monkeypatch, tmp_path, "cache/uv/archive-v0/abc123", which={"uvx": "C:\\Users\\a\\uvx.exe"})
    connect.connect("cursor", work=True)
    entry = json.loads(targets["cursor"].read_text())["mcpServers"]["veilkeep"]
    assert entry == {"command": "C:\\Users\\a\\uvx.exe", "args": ["--from", "veilkeep", "veilkeep-work-mcp"]}
    connect.connect("codex")
    parsed = tomllib.loads(targets["codex"].read_text())  # Windows backslashes stay valid TOML
    assert parsed["mcp_servers"]["veilkeep"] == {"command": "C:\\Users\\a\\uvx.exe", "args": ["--from", "veilkeep", "veilkeep-mcp"]}
    message = connect.connect("claude-code", dry_run=True)
    assert message.splitlines()[0].endswith("-- C:\\Users\\a\\uvx.exe --from veilkeep veilkeep-mcp")
