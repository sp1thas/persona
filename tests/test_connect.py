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
    """Every app's config under a temp home (never the real one)."""
    home = tmp_path / "home"
    paths = connect.app_paths(home=home, environ={})
    for app, path in paths.items():
        monkeypatch.setitem(connect.APPS, app, path)
    return paths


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


# --- every target, per OS ---------------------------------------------------------------

JSON_TARGETS = {  # app -> (servers key, extra fields)
    "claude-desktop": ("mcpServers", {}),
    "cursor": ("mcpServers", {}),
    "windsurf": ("mcpServers", {}),
    "gemini": ("mcpServers", {}),
    "vscode": ("servers", {"type": "stdio"}),
    "zed": ("context_servers", {"source": "custom"}),
}


def test_every_app_has_a_format_and_a_path():
    assert set(connect.FORMATS) == set(connect.APPS)
    assert set(connect.APPS) >= {"claude-code", "claude-desktop", "cursor", "windsurf", "zed", "vscode", "gemini", "codex"}


@pytest.mark.parametrize(
    ("platform", "env", "expected"),
    [
        ("darwin", {}, {
            "claude-desktop": "Library/Application Support/Claude/claude_desktop_config.json",
            "vscode": "Library/Application Support/Code/User/mcp.json",
            "zed": ".config/zed/settings.json",
        }),
        ("linux", {}, {
            "claude-desktop": ".config/Claude/claude_desktop_config.json",
            "vscode": ".config/Code/User/mcp.json",
            "zed": ".config/zed/settings.json",
        }),
        ("linux", {"XDG_CONFIG_HOME": "XDG"}, {
            "claude-desktop": "XDG/Claude/claude_desktop_config.json",
            "zed": "XDG/zed/settings.json",
        }),
        ("win32", {"APPDATA": "Roaming"}, {
            "claude-desktop": "Roaming/Claude/claude_desktop_config.json",
            "vscode": "Roaming/Code/User/mcp.json",
            "zed": "Roaming/Zed/settings.json",
        }),
        ("win32", {}, {"claude-desktop": "AppData/Roaming/Claude/claude_desktop_config.json"}),
    ],
)
def test_config_paths_per_os(tmp_path, platform, env, expected):
    env = {k: str(tmp_path / v) for k, v in env.items()}
    paths = connect.app_paths(home=tmp_path, platform=platform, environ=env)
    for app, relative in expected.items():
        assert paths[app] == tmp_path / relative, app
    # The same on every OS, relative to the home folder.
    assert paths["cursor"] == tmp_path / ".cursor" / "mcp.json"
    assert paths["windsurf"] == tmp_path / ".codeium" / "windsurf" / "mcp_config.json"
    assert paths["gemini"] == tmp_path / ".gemini" / "settings.json"
    assert paths["codex"] == tmp_path / ".codex" / "config.toml"
    assert paths["claude-code"] is None


def test_codex_home_is_honoured(tmp_path):
    paths = connect.app_paths(home=tmp_path, platform="linux", environ={"CODEX_HOME": str(tmp_path / "cx")})
    assert paths["codex"] == tmp_path / "cx" / "config.toml"


@pytest.mark.parametrize("app", sorted(JSON_TARGETS))
def test_each_json_target_gets_its_entry_and_keeps_the_rest(targets, app):
    key, extra = JSON_TARGETS[app]
    path = targets[app]
    path.parent.mkdir(parents=True)
    original = {key: {"other": {"command": "x"}}, "theme": "dark"}
    path.write_text(json.dumps(original), encoding="utf-8")
    connect.connect(app, work=True)
    config = json.loads(path.read_text(encoding="utf-8"))
    entry = config[key]["veilkeep"]
    assert {k: entry[k] for k in extra} == extra
    assert PurePath(entry["command"]).stem.lower() == "veilkeep-work-mcp" or "veilkeep-work-mcp" in entry["args"]
    assert config[key]["other"] == {"command": "x"} and config["theme"] == "dark"
    assert json.loads(path.with_name(path.name + ".bak").read_text(encoding="utf-8")) == original
    connect.connect(app)  # idempotent: still one entry, now personal
    assert list(json.loads(path.read_text(encoding="utf-8"))[key]) == ["other", "veilkeep"]


@pytest.mark.parametrize("app", ["vscode", "zed"])
def test_jsonc_comments_and_trailing_commas_are_accepted(targets, app):
    key, _ = JSON_TARGETS[app]
    path = targets[app]
    path.parent.mkdir(parents=True)
    text = f'{{\n  // my settings\n  "url": "https://example.test/a//b", /* keep */\n  "{key}": {{}},\n}}\n'
    path.write_text(text, encoding="utf-8")
    message = connect.connect(app)
    config = json.loads(path.read_text(encoding="utf-8"))
    assert config["url"] == "https://example.test/a//b"  # "//" inside a string is not a comment
    assert "veilkeep" in config[key]
    assert "comments were dropped" in message
    assert path.with_name(path.name + ".bak").read_text(encoding="utf-8") == text


def test_invalid_json_is_refused_and_left_alone(targets):
    path = targets["windsurf"]
    path.parent.mkdir(parents=True)
    path.write_text("{ not json", encoding="utf-8")
    with pytest.raises(ValueError, match="not valid JSON"):
        connect.connect("windsurf")
    assert path.read_text(encoding="utf-8") == "{ not json"


def test_a_non_object_servers_key_is_refused(targets):
    path = targets["gemini"]
    path.parent.mkdir(parents=True)
    path.write_text('{"mcpServers": []}', encoding="utf-8")
    with pytest.raises(ValueError, match="not a JSON object"):
        connect.connect("gemini")


def test_legacy_entry_is_replaced_in_vscode_too(targets):
    path = targets["vscode"]
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"servers": {"persona": {"type": "stdio", "command": "/x/persona-mcp"}}}), encoding="utf-8")
    connect.connect("vscode")
    assert list(json.loads(path.read_text(encoding="utf-8"))["servers"]) == ["veilkeep"]


def test_connect_all_connects_installed_apps_and_skips_the_rest(targets, monkeypatch):
    monkeypatch.setattr(connect.shutil, "which", lambda name: None)  # no `claude` CLI
    targets["cursor"].parent.mkdir(parents=True)
    targets["zed"].parent.mkdir(parents=True)
    targets["windsurf"].parent.mkdir(parents=True)
    targets["windsurf"].write_text("{ broken", encoding="utf-8")
    result = connect.connect_all(work=True)
    assert [m.splitlines()[-1].split(" is connected to ")[1].split(" ")[0] for m in result["connected"]] == ["cursor", "zed"]
    assert [f.split(":")[0] for f in result["failed"]] == ["windsurf"]
    assert set(result["skipped"]) == {"claude-code", "claude-desktop", "gemini", "vscode", "codex"}
    assert targets["cursor"].exists() and targets["zed"].exists()
    assert not targets["gemini"].exists()  # never creates an app's folder


def test_connect_all_dry_run_writes_nothing(targets, monkeypatch):
    monkeypatch.setattr(connect.shutil, "which", lambda name: "/usr/bin/claude" if name == "claude" else None)
    targets["codex"].parent.mkdir(parents=True)
    result = connect.connect_all(dry_run=True)
    assert len(result["connected"]) == 2 and result["connected"][0].startswith("Would run: claude mcp add")
    assert not targets["codex"].exists()


def test_connect_writes_windows_locations(tmp_path, monkeypatch):
    home = tmp_path / "Users" / "alex"
    appdata = home / "AppData" / "Roaming"
    paths = connect.app_paths(home=home, platform="win32", environ={"APPDATA": str(appdata)})
    for app, path in paths.items():
        monkeypatch.setitem(connect.APPS, app, path)
    for app in ("claude-desktop", "vscode", "zed", "cursor", "windsurf", "gemini", "codex"):
        connect.connect(app)
    assert (appdata / "Claude" / "claude_desktop_config.json").exists()
    assert (appdata / "Code" / "User" / "mcp.json").exists()
    assert (appdata / "Zed" / "settings.json").exists()
    assert (home / ".codex" / "config.toml").exists()
