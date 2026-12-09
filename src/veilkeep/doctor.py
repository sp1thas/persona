"""`veilkeep doctor`: is this install healthy? Every failed check comes with a fix.

Checks the server binary apps will start, the configured folders, file permissions,
and, for each installed app, whether Veilkeep is registered with a command that exists.
Read-only: it never changes a file.
"""

from __future__ import annotations

import os
import shutil
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

from veilkeep import __version__, check, config, connect, encryption, migrate
from veilkeep.store import VeilkeepError

OK, WARN, FAIL, SKIP = "ok", "warn", "FAIL", "skip"


@dataclass(frozen=True)
class Finding:
    status: str  # OK, WARN, FAIL or SKIP
    label: str
    detail: str = ""
    fix: str = ""  # set for every WARN and FAIL


def _runnable(command: str) -> bool:
    """Whether a registered command can be started: an existing file, or a name found on PATH."""
    path = Path(command)
    return path.is_file() if path.is_absolute() else shutil.which(command) is not None


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def _binary() -> list[Finding]:
    findings = [Finding(OK, "version", f"veilkeep {__version__}, Python {sys.version.split()[0]} ({sys.executable})")]
    for work in (False, True):
        command = connect.server_command(work)
        label = "work server" if work else "server"
        if _runnable(command[0]):
            how = " (uvx rebuilds it on demand)" if connect.is_ephemeral_install() else ""
            findings.append(Finding(OK, label, " ".join(command) + how))
        else:
            findings.append(Finding(
                FAIL, label, f"{command[0]} not found",
                "reinstall Veilkeep (`uv tool install veilkeep`, or `just setup` in a clone), then run `veilkeep connect --all` again",
            ))
    return findings


def _permissions(paths: config.Paths) -> list[Finding]:
    if not check.POSIX_PERMISSIONS:
        if paths.vault_dir is None:
            return []
        notes = check.windows_vault_notes(paths.vault_dir, os.environ)
        findings = [Finding(SKIP, "permissions", notes[0])]
        findings += [Finding(WARN, "vault location", note, "see docs/security.md (Windows)") for note in notes[1:]]
        return findings
    wanted: list[tuple[Path | None, int]] = [
        (paths.vault_file, 0o600), (paths.vault_dir, 0o700), (paths.config_file, 0o600), (paths.state_dir, 0o700),
    ]
    findings = []
    for path, mode in wanted:
        if path is None or not path.exists():
            continue
        if _mode(path) & 0o077:
            findings.append(Finding(
                FAIL, "permissions", f"{path} is {oct(_mode(path))[2:]}, others can read it", f"chmod {oct(mode)[2:]} '{path}'",
            ))
    loose = check.loose_data_permissions(paths)
    if loose:
        shown = ", ".join(str(path) for path, _ in loose[:3]) + (f" and {len(loose) - 3} more" if len(loose) > 3 else "")
        findings.append(Finding(
            WARN, "data permissions", f"other users can read {shown}", "veilkeep check --fix  (makes them owner-only)",
        ))
    return findings or [Finding(OK, "permissions", "vault, config, state and data are owner-only")]


def _encryption(paths: config.Paths) -> list[Finding]:
    """Is the vault encrypted, and can this device open it? Reads the keychain, never prints the key."""
    vault_file = paths.vault_file
    if vault_file is None or not vault_file.exists():
        return []
    if not encryption.is_encrypted(vault_file):
        return [Finding(OK, "encryption", "off: plaintext tokens.yaml (optional, see docs/security.md)")]
    findings = []
    stray = encryption.plaintext_path(vault_file)
    if stray.exists():
        findings.append(Finding(FAIL, "encryption", f"a plaintext {stray.name} sits next to the encrypted vault and is ignored",
                                f"compare it with the encrypted vault, then delete '{stray}'"))
    if not encryption.available():
        return findings + [Finding(FAIL, "encryption", "the vault is encrypted but age/keychain support is missing",
                                   encryption.INSTALL_HINT)]
    try:
        encryption.decrypt_file(vault_file)
    except VeilkeepError as exc:
        return findings + [Finding(FAIL, "encryption", str(exc),
                                   "veilkeep init --encrypt-vault --identity-file FILE  (the key from your first device)")]
    entry = f"{encryption.KEYCHAIN_SERVICE} / {encryption.keychain_entry(vault_file)}"
    return findings + [Finding(OK, "encryption", f"on: {vault_file.name} (age), key in the OS keychain ({entry})")]


def _folders(overrides: dict) -> tuple[list[Finding], config.Paths | None]:
    try:
        paths = config.resolve(**overrides)
    except config.ConfigError as exc:
        return [Finding(FAIL, "folders", str(exc), "run `veilkeep init`")], None
    findings = [Finding(OK, "folders", f"data {paths.data_dir}")]
    if paths.vault_dir is None:
        findings.append(Finding(WARN, "vault", "no vault folder configured: names can't be tokenized",
                                "run `veilkeep init --vault-dir PATH`"))
    elif paths.vault_file is None or not paths.vault_file.exists():
        findings.append(Finding(FAIL, "vault", f"{paths.vault_file} is missing", "run `veilkeep init` to create it"))
    else:
        findings.append(Finding(OK, "vault", str(paths.vault_dir)))
    if migrate.needs_migration(paths):
        findings.append(Finding(FAIL, "data format", "files use an older data format", "run `veilkeep migrate`"))
    return findings, paths


def _apps() -> list[Finding]:
    findings = []
    for app in connect.APPS:
        label = f"app {app}"
        if not connect.installed(app):
            findings.append(Finding(SKIP, label, "not installed"))
            continue
        try:
            command = connect.registration(app)
        except (OSError, ValueError, RuntimeError) as exc:
            findings.append(Finding(FAIL, label, f"can't read its config: {exc}", "fix or move the file, then `veilkeep connect " + app + "`"))
            continue
        if command is None:
            findings.append(Finding(WARN, label, "installed, Veilkeep not registered", f"veilkeep connect {app}  (add --work for a work tool)"))
        elif not command or not _runnable(command[0]):
            findings.append(Finding(FAIL, label, f"registered command not found: {' '.join(command) or '(empty)'}",
                                    f"veilkeep connect {app}  (re-registers the current command)"))
        else:
            mode = "work" if any(Path(part).stem.lower() == "veilkeep-work-mcp" for part in command) else "personal"
            findings.append(Finding(OK, label, f"{mode} mode: {' '.join(command)}"))
    return findings


def doctor(overrides: dict | None = None) -> list[Finding]:
    overrides = {k: v for k, v in (overrides or {}).items() if v is not None}
    findings = _binary()
    folder_findings, paths = _folders(overrides)
    findings += folder_findings
    if paths is not None:
        try:
            findings += _permissions(paths)
        except (OSError, VeilkeepError) as exc:
            findings.append(Finding(FAIL, "permissions", str(exc), "check that the folders are readable"))
        findings += _encryption(paths)
    return findings + _apps()


def format_report(findings: list[Finding]) -> str:
    lines = []
    for f in findings:
        lines.append(f"{f.status:<4}  {f.label:<20} {f.detail}".rstrip())
        if f.fix and f.status in (WARN, FAIL):
            lines.append(f"{'':<26} fix: {f.fix}")
    failed = sum(f.status == FAIL for f in findings)
    lines.append("")
    lines.append(f"{failed} problem(s) found." if failed else "No problems found.")
    return "\n".join(lines)
