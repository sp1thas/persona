"""`veilkeep connect <app>` / `--all`: register veilkeep-mcp with apps in one step.

Edits each app's own MCP config (a `.bak` copy is kept) or, for Claude Code, runs
`claude mcp add`. `--work` registers `veilkeep-work-mcp`: private topics hidden.
Config locations follow each app's conventions on macOS, Linux and Windows.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

NAME = "veilkeep"  # name the server is registered under
LEGACY_NAME = "persona"  # its name before the rename


@dataclass(frozen=True)
class Format:
    """How an app stores MCP servers: a TOML table (Codex) or a key in a JSON file."""

    kind: str  # "json", "toml" or "cli"
    key: str = "mcpServers"  # JSON object that holds the servers
    extra: tuple[tuple[str, str], ...] = ()  # fixed fields each entry needs (VS Code, Zed)


FORMATS: dict[str, Format] = {
    "claude-code": Format("cli"),
    "claude-desktop": Format("json"),
    "cursor": Format("json"),
    "windsurf": Format("json"),
    "gemini": Format("json"),
    "vscode": Format("json", key="servers", extra=(("type", "stdio"),)),
    "zed": Format("json", key="context_servers", extra=(("source", "custom"),)),
    "codex": Format("toml"),
}


def app_paths(
    home: Path | None = None, platform: str | None = None, environ: Mapping[str, str] | None = None
) -> dict[str, Path | None]:
    """Each app's MCP config file on this OS (None for Claude Code, which has a CLI)."""
    home = home or Path.home()
    platform = platform or sys.platform
    env = os.environ if environ is None else environ
    if platform == "win32":
        appdata = Path(env.get("APPDATA") or home / "AppData" / "Roaming")
        claude, code, zed = appdata / "Claude", appdata / "Code" / "User", appdata / "Zed"
    else:
        xdg = Path(env.get("XDG_CONFIG_HOME") or home / ".config")
        zed = home / ".config" / "zed" if platform == "darwin" else xdg / "zed"
        if platform == "darwin":
            support = home / "Library" / "Application Support"
            claude, code = support / "Claude", support / "Code" / "User"
        else:
            claude, code = xdg / "Claude", xdg / "Code" / "User"
    codex = Path(env["CODEX_HOME"]) if env.get("CODEX_HOME") else home / ".codex"
    return {
        "claude-code": None,
        "claude-desktop": claude / "claude_desktop_config.json",
        "cursor": home / ".cursor" / "mcp.json",
        "windsurf": home / ".codeium" / "windsurf" / "mcp_config.json",
        "gemini": home / ".gemini" / "settings.json",
        "vscode": code / "mcp.json",
        "zed": zed / "settings.json",
        "codex": codex / "config.toml",
    }


APPS: dict[str, Path | None] = app_paths()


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


def _strip_jsonc(text: str) -> str:
    """Drop // and /* */ comments and trailing commas (VS Code and Zed allow them), outside strings."""
    out: list[str] = []
    i, n, in_string = 0, len(text), False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 1
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
            out.append(ch)
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        else:
            out.append(ch)
        i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def _load_json(path: Path) -> tuple[dict, bool]:
    """The file's JSON object (empty if missing or blank), and whether comments had to be dropped."""
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if not text.strip():
        return {}, False
    try:
        data, lossy = json.loads(text), False
    except json.JSONDecodeError:
        try:
            data, lossy = json.loads(_strip_jsonc(text)), True
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path} is not valid JSON ({exc}); fix it or move it away, then retry") from None
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not hold a JSON object")
    return data, lossy


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    path.write_text(text, encoding="utf-8")


def _is_legacy_entry(entry: object) -> bool:
    """The entry from before the rename: named "persona" and running persona-mcp."""
    return isinstance(entry, dict) and "persona-mcp" in json.dumps(entry)


def _json_config(path: Path, fmt: Format, work: bool, dry_run: bool) -> str:
    config, lossy = _load_json(path)
    servers = config.setdefault(fmt.key, {})
    if not isinstance(servers, dict):
        raise ValueError(f"{path}: `{fmt.key}` is not a JSON object")
    if _is_legacy_entry(servers.get(LEGACY_NAME)):
        del servers[LEGACY_NAME]  # replaced by "veilkeep"
    command, args = server_invocation(work)
    servers[NAME] = {**dict(fmt.extra), "command": command, "args": args}
    if not dry_run:
        _write(path, json.dumps(config, indent=2, ensure_ascii=False) + "\n")
    note = f" (its comments were dropped; the original is in {path.name}.bak)" if lossy else ""
    return f"{'Would write' if dry_run else 'Updated'} {path}{note}"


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
        _write(path, text)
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
    fmt = FORMATS[app]
    if fmt.kind == "cli":
        message = _claude_code(work, dry_run)
    else:
        target = APPS[app]
        assert target is not None  # only claude-code has no config file
        message = _codex_config(target, work, dry_run) if fmt.kind == "toml" else _json_config(target, fmt, work, dry_run)
    mode = "work mode (private topics hidden)" if work else "personal mode (all topics)"
    restart = "" if fmt.kind == "cli" else f" Restart {app} to load it."
    return f"{message}\nVeilkeep is connected to {app} in {mode}.{restart}"


def installed(app: str) -> bool:
    """Whether the app looks installed: its config folder exists (Claude Code: `claude` is on PATH)."""
    target = APPS[app]
    return shutil.which("claude") is not None if target is None else target.parent.is_dir()


def connect_all(*, work: bool = False, dry_run: bool = False) -> dict[str, list[str]]:
    """Connect every installed app; one app's error doesn't stop the rest.

    Returns messages for the apps `connected`, errors for those that `failed`, and the
    apps `skipped` because they don't look installed.
    """
    result: dict[str, list[str]] = {"connected": [], "failed": [], "skipped": []}
    for app in APPS:
        if not installed(app):
            result["skipped"].append(app)
            continue
        try:
            result["connected"].append(connect(app, work=work, dry_run=dry_run))
        except (OSError, ValueError, RuntimeError) as exc:
            result["failed"].append(f"{app}: {exc}")
    return result
