"""`veilkeep migrate`: convert the first (v1) data layout to the current one.

v1: core.md + modules/*.md (front-matter: module, description, covers, sensitivity,
updated), policy.yaml, inbox/, changelog/.
Now: core.md + topics/*.md (front-matter: description, private).

The whole data folder is backed up to <state_dir>/backups/ first (not synced).
Pending inbox entries move to a "To review" section of their topic.
"""

from __future__ import annotations

import os
import re
import shutil
from datetime import datetime

import yaml

from veilkeep import check, store
from veilkeep.config import Paths
from veilkeep.store import CORE, Topic
from veilkeep.vault import Vault

V1_INBOX_ENTRY = re.compile(r"^- \[[0-9a-f]{8}\] \S+ client=\S+ module=(?P<module>\S+) :: (?P<text>.*)$")


def needs_migration(paths: Paths) -> bool:
    return any((paths.data_dir / item).exists() for item in check.V1_LEFTOVERS)


def _convert_meta(meta: dict) -> dict:
    new = {}
    if meta.get("description"):
        new["description"] = meta["description"]
    if meta.get("sensitivity") == "high":
        new["private"] = True
    return new


def migrate(paths: Paths) -> dict:
    data = paths.data_dir
    if not needs_migration(paths):
        return {"migrated": False}

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = paths.state_dir / "backups" / f"v1-{stamp}"
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(data, backup / "data")
    os.chmod(backup, 0o700)

    topics: list[dict] = []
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

    fixed = check.check(paths, fix=True)["fixed"]
    for name in store.topic_names(data):
        topic = store.load(data, name)
        topics.append({"topic": name, "private": topic.private, "facts": len(topic.facts())})

    return {
        "migrated": True,
        "backup": str(backup),
        "topics": topics,
        "inbox_moved_to_review": moved,
        "old_policy": policy,
        "tokenized": fixed,
        "skipped": skipped,
    }
