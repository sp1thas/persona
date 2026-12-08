"""Resolve where personal data lives.

Precedence (most specific wins): explicit arguments > environment variables >
config file. There is deliberately no default data dir here: if nothing is set we
fail rather than silently create a profile somewhere unexpected. Only `veilkeep init`
offers defaults (~/veilkeep/data and ~/veilkeep/vault), and saves what was chosen.
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

from veilkeep.store import atomic_write

ENV_CONFIG = "VEILKEEP_CONFIG"
ENV_DATA = "VEILKEEP_DATA_DIR"
ENV_VAULT = "VEILKEEP_VAULT_DIR"
ENV_STATE = "VEILKEEP_STATE_DIR"
ENV_DEVICE = "VEILKEEP_DEVICE"

DEFAULT_CONFIG = Path("~/.config/veilkeep/config.toml")
DEFAULT_STATE = Path("~/.local/state/veilkeep")

# The project was called "persona" before it became Veilkeep. Existing installs keep working:
# the old PERSONA_* variables and the old default folders are still honoured (deprecated).
LEGACY_CONFIG = Path("~/.config/persona/config.toml")
LEGACY_STATE = Path("~/.local/state/persona")


def _env(name: str) -> str | None:
    """Value of VEILKEEP_X, falling back to the deprecated PERSONA_X."""
    return os.environ.get(name) or os.environ.get("PERSONA_" + name.removeprefix("VEILKEEP_"))


def _default(new: Path, legacy: Path) -> Path:
    """The new default folder, unless only the old one exists (an install from before the rename)."""
    if not new.expanduser().exists() and legacy.expanduser().exists():
        return legacy
    return new


def source_checkout(module_file: str | os.PathLike = __file__) -> Path | None:
    """The Veilkeep code repo this module runs from, or None for an installed wheel.

    Only an editable install (or running from a clone) has one: the module sits at
    `<repo>/src/veilkeep/config.py` next to the repo's `pyproject.toml`. A wheel lives in
    site-packages, where no such layout exists.
    """
    here = Path(module_file).resolve()
    if len(here.parents) < 3 or here.parents[1].name != "src":
        return None
    root = here.parents[2]
    return root if (root / "pyproject.toml").is_file() else None


# Data must never live inside the code repo; there is none to protect in an installed wheel.
REPO_ROOT = source_checkout()


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Paths:
    data_dir: Path
    vault_dir: Path | None
    state_dir: Path
    config_file: Path

    @property
    def vault_file(self) -> Path | None:
        """`tokens.yaml`, or `tokens.yaml.age` once the vault is encrypted (see encryption.py)."""
        if self.vault_dir is None:
            return None
        encrypted = self.vault_dir / "tokens.yaml.age"
        return encrypted if encrypted.exists() else self.vault_dir / "tokens.yaml"

    def as_dict(self) -> dict:
        return {
            "data_dir": str(self.data_dir),
            "vault_dir": str(self.vault_dir) if self.vault_dir else None,
            "state_dir": str(self.state_dir),
            "config_file": str(self.config_file),
            "data_in_syncthing": in_syncthing(self.data_dir),
            "vault_in_syncthing": in_syncthing(self.vault_dir) if self.vault_dir else None,
        }


def hostname() -> str:
    """Device name used for per-device inbox and changelog files."""
    name = _env(ENV_DEVICE) or ""
    if not name and sys.platform == "darwin":
        try:
            name = subprocess.run(
                ["scutil", "--get", "LocalHostName"], capture_output=True, text=True, check=True
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            name = ""
    if not name:
        raw = socket.gethostname()
        # An IP-like hostname (common on some networks) would collapse to "192"; keep it whole.
        name = raw if raw.replace(".", "").isdigit() else raw.split(".")[0]
    return re.sub(r"[^A-Za-z0-9-]", "-", name).strip("-") or "unknown-host"


def _expand(value: str | os.PathLike | None) -> Path | None:
    if value in (None, ""):
        return None
    return Path(os.path.expandvars(str(value))).expanduser().resolve()


def config_path(explicit: str | os.PathLike | None = None) -> Path:
    path = _expand(explicit or _env(ENV_CONFIG) or _default(DEFAULT_CONFIG, LEGACY_CONFIG))
    assert path is not None  # DEFAULT_CONFIG is never empty
    return path


def read_config(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open("rb") as fh:
        return tomllib.load(fh)


def resolve(
    data_dir: str | None = None,
    vault_dir: str | None = None,
    state_dir: str | None = None,
    config_file: str | None = None,
    *,
    require_existing: bool = True,
) -> Paths:
    cfg_path = config_path(config_file)
    cfg = read_config(cfg_path)

    def pick(arg, env, key):
        return _expand(arg or _env(env) or cfg.get(key))

    data = pick(data_dir, ENV_DATA, "data_dir")
    vault = pick(vault_dir, ENV_VAULT, "vault_dir")
    state = pick(state_dir, ENV_STATE, "state_dir") or _expand(_default(DEFAULT_STATE, LEGACY_STATE))

    assert state is not None  # DEFAULT_STATE is never empty
    if data is None:
        raise ConfigError(
            f"No data dir configured. Pass --data-dir, set {ENV_DATA}, "
            f"or run `veilkeep init` (writes {cfg_path})."
        )

    paths = Paths(data_dir=data, vault_dir=vault, state_dir=state, config_file=cfg_path)
    validate(paths, require_existing=require_existing)
    return paths


def git_root(path: Path) -> Path | None:
    for candidate in (path, *path.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def in_syncthing(path: Path) -> bool:
    return any((candidate / ".stfolder").exists() for candidate in (path, *path.parents))


def _is_within(child: Path, parent: Path) -> bool:
    return child == parent or parent in child.parents


def check_location(name: str, path: Path, *, require_existing: bool = True) -> None:
    if require_existing and not path.is_dir():
        raise ConfigError(f"{name} does not exist: {path} (run `veilkeep init`)")
    if REPO_ROOT is not None and _is_within(path, REPO_ROOT):
        raise ConfigError(f"{name} must live outside the Veilkeep code repo: {path}")
    repo = git_root(path)
    if repo is not None:
        raise ConfigError(f"{name} is inside a git repository ({repo}); personal data must not be: {path}")


def check_separate(data_dir: Path | None, vault_dir: Path | None) -> None:
    if data_dir and vault_dir and (_is_within(vault_dir, data_dir) or _is_within(data_dir, vault_dir)):
        raise ConfigError("data_dir and vault_dir must be separate folders (neither inside the other)")


def validate(paths: Paths, *, require_existing: bool = True) -> None:
    check_location("data_dir", paths.data_dir, require_existing=require_existing)
    if paths.vault_dir:
        check_location("vault_dir", paths.vault_dir, require_existing=require_existing)
    check_separate(paths.data_dir, paths.vault_dir)


def _toml_str(value: Path | str) -> str:
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _toml_value(value: object) -> str | None:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, str | Path):
        return _toml_str(value)
    return None  # tables and lists are not written back; config.toml has none


PATH_KEYS = ("data_dir", "vault_dir", "state_dir")


def write_config(
    path: Path,
    data_dir: Path | None = None,
    vault_dir: Path | None = None,
    state_dir: Path | None = None,
) -> dict:
    """Merge the given keys into the config file and return the result. Other settings are kept."""
    cfg = read_config(path)
    for key, value in (("data_dir", data_dir), ("vault_dir", vault_dir), ("state_dir", state_dir)):
        if value is not None:
            cfg[key] = str(value)
    lines = ["# veilkeep config (per device). See docs/setup.md."]
    lines += [f"{key} = {_toml_str(cfg[key])}" for key in PATH_KEYS if key in cfg]
    for key, value in cfg.items():
        rendered = _toml_value(value)
        if key not in PATH_KEYS and rendered is not None:
            lines.append(f"{key} = {rendered}")
    atomic_write(path, "\n".join(lines) + "\n", mode=0o600)
    return cfg


def setting(paths: Paths, key: str, default: object = None) -> object:
    """An optional setting from the config file, re-read on every call (so no restart is needed)."""
    try:
        return read_config(paths.config_file).get(key, default)
    except (OSError, tomllib.TOMLDecodeError):
        return default


def flag(paths: Paths, key: str) -> bool:
    """A true/false setting; anything but `true` (or "true", "yes", "on", 1) is false."""
    value = setting(paths, key, False)
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "on", "1"}
    return value is True or value == 1
