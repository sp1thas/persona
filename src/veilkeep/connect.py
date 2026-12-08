"""`veilkeep connect <app>`: register veilkeep-mcp with an app in one step.

Edits the app's own MCP config (a `.bak` copy is kept) or, for Claude Code, runs
`claude mcp add`. `--work` registers `veilkeep-mcp --work`: private topics hidden.
"""

from __future__ import annotations

import json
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


def server_command(work: bool = False) -> str:
    """Absolute path, so GUI apps that don't see your shell PATH can start it.

    Work apps get their own command, `veilkeep-work-mcp`: a server that is work mode by
    construction (no flag to drop), and that never keeps private topics or vault entries.
    """
    name = "veilkeep-work-mcp" if work else "veilkeep-mcp"
    sibling = Path(sys.executable).parent / name  # same install as the running CLI
    return shutil.which(name) or (str(sibling) if sibling.exists() else name)


def _args(work: bool) -> list[str]:
    return []


def _json_config(path: Path, work: bool, dry_run: bool) -> str:
    config = json.loads(path.read_text(encoding="utf-8")) if path.exists() and path.read_text(encoding="utf-8").strip() else {}
    servers = config.setdefault("mcpServers", {})
    legacy = servers.get(LEGACY_NAME)
    if isinstance(legacy, dict) and "persona-mcp" in str(legacy.get("command", "")):
        del servers[LEGACY_NAME]  # the entry from before the rename; replaced by "veilkeep"
    servers[NAME] = {"command": server_command(work), "args": _args(work)}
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
    block = f'[mcp_servers.{NAME}]\ncommand = "{server_command(work)}"\nargs = {json.dumps(_args(work))}\n'
    text = (text + "\n\n" if text else "") + block
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            shutil.copy2(path, path.with_name(path.name + ".bak"))
        path.write_text(text, encoding="utf-8")
    return f"{'Would write' if dry_run else 'Updated'} {path}"


def _claude_code(work: bool, dry_run: bool) -> str:
    add = ["claude", "mcp", "add", NAME, "-s", "user", "--", server_command(work), *_args(work)]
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
