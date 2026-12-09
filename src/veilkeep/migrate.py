"""`veilkeep migrate`: bring the data up to the current data format.

Every data file carries a format version (`format:` in topic front-matter and in the vault;
no marker means format 2, see docs/format.md). Migration runs ordered steps, each converting
the folder from format N to N+1 (`STEPS[N]`), so a folder several versions behind goes
through every step in turn. Before the first step the data folder (and the vault file, when
it is older than current) is backed up to <state_dir>/backups/ (not synced). Files newer
than this version of veilkeep understands are refused and left untouched.

The whole migration (format check, backup, steps, final `check --fix`) runs under one
`store.write_lock`, so a save from an app (through the MCP server) waits for it instead of
landing between the backup and a step or in a half-migrated folder. If another write holds the
lock, migrate waits up to LOCK_TIMEOUT seconds, then stops without changing anything.

Migration changes are recorded in the change log (source "migrate"), but `veilkeep undo` does
not revert them: their `before` text is in the older format (or was a file that the step moved),
so restoring it would leave a half-migrated folder. The backup is the way back.

Step 1 -> 2 converts the first layout:
v1: core.md + modules/*.md (front-matter: module, description, covers, sensitivity,
updated), policy.yaml, inbox/, changelog/.
Now: core.md + topics/*.md (front-matter: format, description, private).
Pending inbox entries move to a "To review" section of their topic.
"""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import yaml

from veilkeep import check, store
from veilkeep.config import Paths
from veilkeep.store import CORE, Topic, VeilkeepError
from veilkeep.vault import Vault, vault_format

V1_INBOX_ENTRY = re.compile(r"^- \[[0-9a-f]{8}\] \S+ client=\S+ module=(?P<module>\S+) :: (?P<text>.*)$")


def topic_format(path: Path) -> int:
    """The format version of one topic file. Raises FormatError for a newer file."""
    meta, _ = store.parse(path.read_text(encoding="utf-8"))
    return store.file_format(meta.get(store.FORMAT_KEY), str(path))


def file_formats(paths: Paths) -> dict[str, int]:
    """The format version of every data file, by path. Raises FormatError for a newer file."""
    versions = {}
    for name in store.topic_names(paths.data_dir):
        path = store.topic_path(paths.data_dir, name)
        versions[str(path)] = topic_format(path)
    if paths.vault_file is not None and paths.vault_file.exists():
        versions[str(paths.vault_file)] = vault_format(paths.vault_file)
    return versions


def data_format(paths: Paths) -> int:
    """The format of the data as a whole: its oldest file (1 for the first layout)."""
    versions = file_formats(paths)
    if any((paths.data_dir / item).exists() for item in check.V1_LEFTOVERS):
        return 1
    return min(versions.values(), default=store.FORMAT_VERSION)


def needs_migration(paths: Paths) -> bool:
    try:
        return data_format(paths) < store.FORMAT_VERSION
    except (VeilkeepError, OSError, yaml.YAMLError):
        return False  # broken or newer files: `check` and the loaders report those


def _convert_meta(meta: dict) -> dict:
    new = {}
    if meta.get("description"):
        new["description"] = meta["description"]
    if meta.get("sensitivity") == "high":
        new["private"] = True
    return new


def _v1_to_v2(paths: Paths) -> dict:
    data = paths.data_dir
    skipped: list[str] = []

    core_path = data / "core.md"
    if core_path.exists():
        _, body = store.parse(core_path.read_text(encoding="utf-8"))
        store.save(Topic(name=CORE, path=core_path, body=body))

    modules = data / "modules"
    if modules.is_dir():
        for path in sorted(modules.glob("*.md")):
            if store.is_conflict(path):
                skipped.append(f"{path.name} (Syncthing conflict copy, left in modules/)")
                continue
            dest = store.topic_path(data, path.stem)
            if dest.exists():
                skipped.append(f"{path.name} (topics/{dest.name} already exists, left in modules/)")
                continue
            meta, body = store.parse(path.read_text(encoding="utf-8"))
            store.save(Topic(name=path.stem, path=dest, meta=_convert_meta(meta), body=body))
            path.unlink()
        if not any(modules.iterdir()):
            modules.rmdir()

    vault = Vault(paths.vault_file)
    moved = 0
    inbox = data / "inbox"
    if inbox.is_dir():
        for path in sorted(inbox.glob("*.md")):
            for line in path.read_text(encoding="utf-8").splitlines():
                match = V1_INBOX_ENTRY.match(line)
                if not match:
                    continue
                name = store.topic_name(match.group("module"))
                if name not in store.topic_names(data):
                    name = CORE
                topic = store.load(data, name)
                text, _ = vault.tokenize(match.group("text"))
                try:
                    topic.body = store.add_fact(topic.body, store.TO_REVIEW, text)
                except store.VeilkeepError:
                    continue  # duplicate
                store.save(topic)
                moved += 1

    policy = {}
    if (data / "policy.yaml").exists():
        clients = (yaml.safe_load((data / "policy.yaml").read_text(encoding="utf-8")) or {}).get("clients", {})
        policy = {client: entry.get("modules", []) for client, entry in clients.items()}

    for item in ("inbox", "changelog"):
        if (data / item).is_dir():
            shutil.rmtree(data / item)
    if (data / "policy.yaml").exists():
        (data / "policy.yaml").unlink()

    # Files hand-marked `format: 1` in an otherwise current layout: restamp them.
    for name in store.topic_names(data):
        if topic_format(store.topic_path(data, name)) < 2:
            store.save(store.load(data, name))
    if paths.vault_file is not None and paths.vault_file.exists() and vault_format(paths.vault_file) < 2:
        Vault(paths.vault_file).save()

    return {"inbox_moved_to_review": moved, "old_policy": policy, "skipped": skipped}


Step = Callable[[Paths], dict]
# STEPS[n] converts format n to n + 1. A new format adds one step here, with tests, and bumps
# store.FORMAT_VERSION. Steps run inside store.migrating_to(n + 1): store.load and Vault accept
# older files, and store.save / Vault.save write marker n + 1. A step must rewrite every file
# it versions (topics, vault), since the data's format is that of its oldest file.
STEPS: dict[int, Step] = {1: _v1_to_v2}


LOCK_TIMEOUT = 120.0  # seconds to wait for an app's write to finish before giving up


def migrate(paths: Paths, *, timeout: float = LOCK_TIMEOUT) -> dict:
    busy = (
        f"another veilkeep write (an app saving through the MCP server, or another command) still held "
        f"the write lock after {timeout:g} seconds. Nothing was migrated. Let it finish (or close the app) "
        "and run `veilkeep migrate` again."
    )
    with store.write_lock(paths.state_dir, timeout=timeout, busy=busy):
        return _migrate(paths)


def _migrate(paths: Paths) -> dict:
    """The migration itself. The caller holds store.write_lock."""
    current = store.FORMAT_VERSION
    version = data_format(paths)  # refuses newer files before anything is touched
    if version >= current:
        return {"migrated": False}
    missing = [n for n in range(version, current) if n not in STEPS]
    if missing:
        raise VeilkeepError(f"no migration step from data format {missing[0]} to {missing[0] + 1}")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = paths.state_dir / "backups" / f"v{version}-{stamp}"
    store.ensure_private_dir(backup)
    shutil.copytree(paths.data_dir, backup / "data")
    os.chmod(backup / "data", store.DIR_MODE)  # copytree keeps the source's (maybe looser) mode
    vault_file = paths.vault_file
    if vault_file is not None and vault_file.exists() and vault_format(vault_file) < current:
        store.ensure_private_dir(backup / "vault")
        shutil.copy2(vault_file, backup / "vault" / vault_file.name)
        os.chmod(backup / "vault" / vault_file.name, 0o600)

    result: dict = {
        "migrated": True,
        "backup": str(backup),
        "from_format": version,
        "to_format": current,
        "inbox_moved_to_review": 0,
        "old_policy": {},
        "skipped": [],
    }
    for step in range(version, current):
        with store.migrating_to(step + 1), store.recording(paths.state_dir, "migrate"):
            result.update(STEPS[step](paths))

    result["tokenized"] = check.check(paths, fix=True, locked=True)["fixed"]
    result["topics"] = []
    for name in store.topic_names(paths.data_dir):
        topic = store.load(paths.data_dir, name)
        result["topics"].append({"topic": name, "private": topic.private, "facts": len(topic.facts())})
    return result
