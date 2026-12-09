"""`veilkeep undo`: the per-device change log and putting a topic back to its previous state.

Every change made by `remember`, `correct`, `check --fix`, `migrate`, `review` and `undo` itself
is appended to <state_dir>/changes.jsonl (see `store.recording`): one JSON line with the topic,
the source, the device, and the whole topic file before and after (tokenised, as stored). The
state dir is per device and never synced, so each device keeps its own log of its own changes.

Undo restores the `before` text of the latest change that hasn't been undone yet (of one topic,
or of any topic), inside `store.write_lock`, and records that as a change too. Undoing again
walks further back. If the file no longer matches what that change left (edited by hand, or
synced from another device), undo refuses unless forced, so it never discards a newer edit.

Changes made by `migrate` are logged but never undone, not even with --force: their `before`
text is in an older data format (or the step moved the file from elsewhere), so restoring it
would leave a half-migrated folder. Undo stops at them (a topic's changes from before its
latest migration aren't offered either) and points to the migration backup.
"""

from __future__ import annotations

import json

from veilkeep import store
from veilkeep.config import Paths
from veilkeep.store import VeilkeepError


def entries(paths: Paths) -> list[dict]:
    """All recorded changes, oldest first. Unreadable lines (e.g. a crash mid-write) are skipped."""
    path = paths.state_dir / store.CHANGES_FILE
    if not path.exists():
        return []
    found = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict) and {"id", "topic", "source"} <= entry.keys():
            found.append(entry)
    return found


def _facts(text: str | None) -> int:
    return 0 if text is None else sum(1 for line in text.split("\n") if line.startswith("- "))


def undoable(paths: Paths, topic: str = "") -> list[dict]:
    """Changes that `undo` could still revert, oldest first. Undo entries are excluded, and so
    are a topic's migration entries and everything before its latest one (see module docstring)."""
    found = entries(paths)
    undone = {e.get("undoes") for e in found}
    migrated = {e["topic"]: i for i, e in enumerate(found) if e["source"] == "migrate"}
    name = store.topic_name(topic) if topic else ""
    return [
        e for i, e in enumerate(found)
        if e["source"] not in ("undo", "migrate") and i > migrated.get(e["topic"], -1)
        and e["id"] not in undone and (not name or e["topic"] == name)
    ]


def _migrated(paths: Paths, topic: str) -> bool:
    name = store.topic_name(topic) if topic else ""
    return any(e["source"] == "migrate" and (not name or e["topic"] == name) for e in entries(paths))


def summary(entry: dict) -> str:
    what = "created" if entry.get("before") is None else "deleted" if entry.get("after") is None else (
        f"{_facts(entry.get('before'))} -> {_facts(entry.get('after'))} facts")
    return f"{entry.get('ts', '?')}  {entry['topic']:<14} {entry['source']:<12} {what}"


def undo(paths: Paths, topic: str = "", *, force: bool = False) -> dict:
    with store.write_lock(paths.state_dir), store.recording(paths.state_dir, "undo"):
        candidates = undoable(paths, topic)
        if not candidates:
            where = f" for {store.topic_name(topic)!r}" if topic else ""
            hint = (
                f". Undo stops at a data migration (the earlier versions are in an older format); the copy "
                f"from before it is in {paths.state_dir / 'backups'}"
                if _migrated(paths, topic) else ""
            )
            raise VeilkeepError(f"nothing to undo{where} on this device{hint}")
        last = candidates[-1]
        name = last["topic"]
        path = store.topic_path(paths.data_dir, name)
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current != last.get("after") and not force:
            raise VeilkeepError(
                f"{name!r} has changed since that {last['source']} ({last.get('ts', '?')}), by hand or from another "
                "device. Nothing was changed. Run `veilkeep undo --force` to restore the earlier version anyway "
                "(the current one is kept in the change log), or edit the file."
            )
        store.restore(paths.data_dir, name, last.get("before"), undoes=last["id"])
        return {
            "topic": name,
            "source": last["source"],
            "ts": last.get("ts"),
            "removed_topic": last.get("before") is None,
            "facts_before": _facts(current),
            "facts_after": _facts(last.get("before")),
        }
