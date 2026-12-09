"""`veilkeep check`: is the data safe and tidy? `--fix` tokenizes real names typed by hand."""

from __future__ import annotations

import os
import stat
from collections.abc import Mapping
from pathlib import Path

from veilkeep import store
from veilkeep.config import Paths
from veilkeep.store import FormatError, VeilkeepError
from veilkeep.vault import Vault, tokens_in

V1_LEFTOVERS = ("modules", "inbox", "changelog", "policy.yaml")


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


POSIX_PERMISSIONS = os.name == "posix"  # False on Windows
CLOUD_FOLDER_ENV = ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")


def _inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
    except (OSError, ValueError):
        return False
    return True


def windows_vault_notes(vault_dir: Path, environ: Mapping[str, str]) -> list[str]:
    """What `check` can tell about the vault on Windows, where POSIX permission bits don't exist.

    Windows protects files with ACLs inherited from their folder, which Veilkeep neither sets
    nor reads (see docs/security.md). What it can check: the vault sits under your user
    profile (whose ACL normally admits only you, SYSTEM and administrators) and outside
    OneDrive, which would upload the plaintext vault.
    """
    notes = [
        "Windows: file permissions are not verified (no POSIX permission bits; files inherit "
        "the access rules of their folder). Checked instead: the vault's location."
    ]
    profile = environ.get("USERPROFILE")
    if profile and not _inside(vault_dir, Path(profile)):
        notes.append(
            f"{vault_dir} is outside your user profile ({profile}), so other accounts on this PC may "
            "be able to read it: move it under your profile."
        )
    for var in CLOUD_FOLDER_ENV:
        cloud = environ.get(var)
        if cloud and _inside(vault_dir, Path(cloud)):
            notes.append(f"{vault_dir} is inside OneDrive ({cloud}), which uploads the plaintext vault: move it out.")
            break
    return notes


def loose_data_permissions(paths: Paths) -> list[tuple[Path, int]]:
    """Data folders and topic files that other users can read: (path, the mode they should have).

    Owner-only means 0o700 for folders and 0o600 for topic files (#93). Empty on Windows,
    which has no POSIX permission bits.
    """
    if not POSIX_PERMISSIONS:
        return []
    data = paths.data_dir
    wanted: list[tuple[Path, int]] = [(data, store.DIR_MODE), (data / "topics", store.DIR_MODE)]
    wanted += [(store.topic_path(data, name), store.FILE_MODE) for name in store.topic_names(data)]
    return [(path, mode) for path, mode in wanted if path.exists() and _mode(path) & 0o077]


def conflicts(paths: Paths) -> list[Path]:
    roots = [paths.data_dir] + ([paths.vault_dir] if paths.vault_dir else [])
    return sorted(p for root in roots if root.exists() for p in root.rglob("*.sync-conflict-*"))


def check(paths: Paths, *, fix: bool = False, locked: bool = False) -> dict:
    """`locked=True`: the caller already holds `store.write_lock` (`migrate`), so don't take it
    again (a second lock on the same file blocks, even in the same process)."""
    if not fix:
        return _check(paths, fix=False)
    if locked:
        with store.recording(paths.state_dir, "check --fix"):
            return _check(paths, fix=True)
    with store.write_lock(paths.state_dir), store.recording(paths.state_dir, "check --fix"):  # --fix rewrites topic files
        return _check(paths, fix=True)


def _check(paths: Paths, *, fix: bool) -> dict:
    problems: list[str] = []  # must be fixed: real names in files, broken files, unknown tokens
    notes: list[str] = []     # worth a look
    fixed: list[str] = []

    vault = Vault(paths.vault_file)
    if not vault.configured:
        notes.append("No vault folder configured: names can't be tokenized or filled in.")
    elif (vault_file := paths.vault_file) is not None and vault_file.exists():
        assert paths.vault_dir is not None  # vault_file exists only when vault_dir is set
        if POSIX_PERMISSIONS:
            if _mode(vault_file) & 0o077:
                problems.append(f"{vault_file} can be read by other users: run chmod 600 on it.")
            if _mode(paths.vault_dir) & 0o077:
                problems.append(f"{paths.vault_dir} can be opened by other users: run chmod 700 on it.")
        else:
            notes += windows_vault_notes(paths.vault_dir, os.environ)

    for path, mode in loose_data_permissions(paths):
        if fix:
            os.chmod(path, mode)
            fixed.append(f"{path}: made owner-only ({oct(mode)[2:]})")
        else:
            kind = "opened" if path.is_dir() else "read"
            problems.append(f"{path} can be {kind} by other users (run `veilkeep check --fix`).")

    for name in store.topic_names(paths.data_dir):
        try:
            topic = store.load(paths.data_dir, name)
        except FormatError as exc:
            problems.append(f"{name}: {exc}")
            continue
        except (VeilkeepError, ValueError) as exc:
            problems.append(f"{name}: can't read the front-matter ({exc}).")
            continue
        meta_text = "\n".join(str(v) for v in topic.meta.values() if isinstance(v, str))  # e.g. description
        leaked = sorted(set(vault.leaks(topic.body)) | set(vault.leaks(meta_text)))
        if leaked and fix:
            topic.body, _ = vault.tokenize(topic.body)
            for key, value in list(topic.meta.items()):
                if isinstance(value, str):
                    topic.meta[key], _ = vault.tokenize(value)
            store.save(topic)
            fixed.append(f"{name}: replaced real names with {', '.join('{{' + t + '}}' for t in leaked)}")
        elif leaked:
            where = "its front-matter" if vault.leaks(meta_text) and not vault.leaks(topic.body) else "it"
            problems.append(f"{name}: {where} contains real names for {', '.join(leaked)} (run `veilkeep check --fix`).")
        unknown = tokens_in(topic.body) - set(vault.values)
        if unknown and vault.configured:
            problems.append(f"{name}: tokens missing from the vault: {', '.join(sorted(unknown))}.")
        review = len(topic.section_facts(store.TO_REVIEW))
        if review:
            notes.append(f"{name}: {review} fact(s) in 'To review'; run `veilkeep review` to accept or reject them.")
        if not topic.facts():
            notes.append(f"{name}: empty.")

    for path in conflicts(paths):
        problems.append(f"Syncthing conflict copy: {path}. Merge it into the original, then delete it.")

    leftovers = [item for item in V1_LEFTOVERS if (paths.data_dir / item).exists()]
    if leftovers:
        notes.append(f"Old-format files found ({', '.join(leftovers)}): run `veilkeep migrate`.")

    return {"ok": not problems, "problems": problems, "notes": notes, "fixed": fixed}


def format_report(result: dict) -> str:
    lines = []
    for title, key in (("Fixed", "fixed"), ("Problems", "problems"), ("Notes", "notes")):
        if result[key]:
            lines += [f"{title}:"] + [f"  - {item}" for item in result[key]]
    return "\n".join(lines) if lines else "All good."
