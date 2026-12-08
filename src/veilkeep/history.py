"""`veilkeep undo`: the per-device change log and putting a topic back to its previous state.

Every change made by `remember`, `correct`, `check --fix`, `migrate`, `review` and `undo` itself
is appended to <state_dir>/changes.jsonl (see `store.recording`): one JSON line with the topic,
the source, the device, and the whole topic file before and after (tokenised, as stored). The
state dir is per device and never synced, so each device keeps its own log of its own changes.

Undo restores the `before` text of the latest change that hasn't been undone yet (of one topic,
or of any topic), inside `store.write_lock`, and records that as a change too. Undoing again
walks further back. If the file no longer matches what that change left (edited by hand, or
synced from another device), undo refuses unless forced, so it never discards a newer edit.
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
    """Changes that `undo` could still revert, oldest first (undo entries themselves excluded)."""
    found = entries(paths)
    undone = {e.get("undoes") for e in found}
    name = store.topic_name(topic) if topic else ""
    return [e for e in found if e["source"] != "undo" and e["id"] not in undone and (not name or e["topic"] == name)]


def summary(entry: dict) -> str:
    what = "created" if entry.get("before") is None else "deleted" if entry.get("after") is None else (
        f"{_facts(entry.get('before'))} -> {_facts(entry.get('after'))} facts")
    return f"{entry.get('ts', '?')}  {entry['topic']:<14} {entry['source']:<12} {what}"


def undo(paths: Paths, topic: str = "", *, force: bool = False) -> dict:
    with store.write_lock(paths.state_dir), store.recording(paths.state_dir, "undo"):
        candidates = undoable(paths, topic)
        if not candidates:
            where = f" for {store.topic_name(topic)!r}" if topic else ""
            raise VeilkeepError(f"nothing to undo{where} on this device")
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
