"""`veilkeep connect <app>`: register veilkeep-mcp with an app in one step.

Edits the app's own MCP config (a `.bak` copy is kept) or, for Claude Code, runs
`claude mcp add`. `--work` registers `veilkeep-work-mcp`: private topics hidden.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
NAME = "veilkeep"  # name the server is registered under
LEGACY_NAME = "persona"  # its name before the rename
APPS = {
    "claude-code": None,  # uses the `claude` CLI
    "claude-desktop": HOME / "Library/Application Support/Claude/claude_desktop_config.json",
    "cursor": HOME / ".cursor/mcp.json",
    "codex": HOME / ".codex/config.toml",
}


PACKAGE = "veilkeep"  # the name on PyPI


def _uv_cache_dir() -> Path:
    """Where uv keeps its cache, which is also where `uvx` builds its throwaway environments."""
    if os.environ.get("UV_CACHE_DIR"):
        return Path(os.environ["UV_CACHE_DIR"]).expanduser()
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "uv" / "cache"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "uv"


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
    except (OSError, ValueError):
        return False
    return True


def is_ephemeral_install() -> bool:
    """True when running from a throwaway environment, such as one `uvx veilkeep` built in uv's cache.

    Its binaries disappear when the cache is cleaned (`uv cache clean`/`prune`, or a newer
    version), so an absolute path to them must never be registered with an app. Persistent
    installs (`uv tool install`, `pipx`, a venv, an editable checkout) live elsewhere.
    """
    prefix = Path(sys.prefix)
    if _is_within(prefix, _uv_cache_dir()):
        return True
    # uv's cache layout, wherever the cache is: <cache>/archive-v0/<hash> or <cache>/builds-v0/<hash>.
    return any(part in ("archive-v0", "builds-v0") for part in prefix.parts)


def server_invocation(work: bool = False) -> tuple[str, list[str]]:
    """The command and arguments an app should run to start the server.

    - Persistent install: the absolute path of `veilkeep-mcp`, so GUI apps that don't see
      your shell PATH can start it.
    - Ephemeral install (`uvx`): `uvx --from veilkeep veilkeep-mcp`, which keeps working after
      uv's cache is cleared because uvx rebuilds the environment on demand.

    Work apps get their own command, `veilkeep-work-mcp`: a server that is work mode by
    construction (no flag to drop), and that never keeps private topics or vault entries.
    """
    name = "veilkeep-work-mcp" if work else "veilkeep-mcp"
    if is_ephemeral_install():
        return shutil.which("uvx") or "uvx", ["--from", PACKAGE, name]
    sibling = Path(sys.executable).parent / name  # same install as the running CLI
    for candidate in (sibling, sibling.with_suffix(".exe")):
        if candidate.exists():
            return str(candidate), []
    return shutil.which(name) or name, []


def server_command(work: bool = False) -> list[str]:
    """The full command line, `[command, *args]`."""
    command, args = server_invocation(work)
    return [command, *args]


def _json_config(path: Path, work: bool, dry_run: bool) -> str:
    config = json.loads(path.read_text(encoding="utf-8")) if path.exists() and path.read_text(encoding="utf-8").strip() else {}
    servers = config.setdefault("mcpServers", {})
    legacy = servers.get(LEGACY_NAME)
    if isinstance(legacy, dict) and "persona-mcp" in str(legacy.get("command", "")):
        del servers[LEGACY_NAME]  # the entry from before the rename; replaced by "veilkeep"
    command, args = server_invocation(work)
    servers[NAME] = {"command": command, "args": args}
    text = json.dumps(config, indent=2) + "\n"
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            shutil.copy2(path, path.with_name(path.name + ".bak"))
        path.write_text(text, encoding="utf-8")
    return f"{'Would write' if dry_run else 'Updated'} {path}"


def _codex_config(path: Path, work: bool, dry_run: bool) -> str:
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    # Drop existing blocks for this server and its pre-rename name (up to the next table header).
    for name in (NAME, LEGACY_NAME):
        text = re.sub(rf"(?ms)^\[mcp_servers\.{name}\]\n.*?(?=^\[|\Z)", "", text)
    text = text.rstrip()
    command, args = server_invocation(work)
    # json.dumps writes valid TOML basic strings (Windows backslashes are escaped).
    block = f"[mcp_servers.{NAME}]\ncommand = {json.dumps(command)}\nargs = {json.dumps(args)}\n"
    text = (text + "\n\n" if text else "") + block
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            shutil.copy2(path, path.with_name(path.name + ".bak"))
        path.write_text(text, encoding="utf-8")
    return f"{'Would write' if dry_run else 'Updated'} {path}"


def _claude_code(work: bool, dry_run: bool) -> str:
    add = ["claude", "mcp", "add", NAME, "-s", "user", "--", *server_command(work)]
    if dry_run:
        return "Would run: " + " ".join(add)
    if not shutil.which("claude"):
        raise RuntimeError("the `claude` command isn't on your PATH")
    for name in (NAME, LEGACY_NAME):  # also drops the pre-rename entry
        subprocess.run(["claude", "mcp", "remove", name, "-s", "user"], capture_output=True)
    result = subprocess.run(add, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"`claude mcp add` failed: {(result.stderr or result.stdout).strip()}")
    return "Registered with Claude Code (user scope): " + " ".join(add[7:])


def connect(app: str, *, work: bool = False, dry_run: bool = False) -> str:
    if app not in APPS:
        raise ValueError(f"unknown app {app!r}; choose one of {', '.join(APPS)}")
    if app == "claude-code":
        message = _claude_code(work, dry_run)
    else:
        target = APPS[app]
        assert target is not None  # only claude-code has no config file
        if app == "codex":
            message = _codex_config(target, work, dry_run)
        else:
            message = _json_config(target, work, dry_run)
    mode = "work mode (private topics hidden)" if work else "personal mode (all topics)"
    restart = "" if app == "claude-code" else f" Restart {app} to load it."
    return f"{message}\nVeilkeep is connected to {app} in {mode}.{restart}"
