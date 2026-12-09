"""`veilkeep migrate` runs under the write lock: a save racing a migration waits for it (#92)."""

import threading
import time

import pytest

from veilkeep import api, history, migrate, store


def _to_v1(paths):
    """Turn the example folder back into the first layout (topics/ was modules/)."""
    (paths.data_dir / "topics").rename(paths.data_dir / "modules")
    assert migrate.needs_migration(paths)


def test_save_during_migration_waits_and_is_not_lost(paths, monkeypatch):
    _to_v1(paths)
    started = threading.Event()
    times = {}
    real_step = migrate.STEPS[1]

    def slow_step(p):
        started.set()
        time.sleep(0.5)  # a save that didn't wait would land in the half-migrated folder now
        result = real_step(p)
        times["migrated"] = time.monotonic()
        return result

    monkeypatch.setitem(migrate.STEPS, 1, slow_step)
    errors = []

    def app_save():
        started.wait(10)
        try:
            api.remember(paths, "family", "Saved by an app during the migration")
            times["saved"] = time.monotonic()
        except Exception as exc:  # surfaced below
            errors.append(exc)

    saver = threading.Thread(target=app_save)
    saver.start()
    result = migrate.migrate(paths)
    saver.join(30)

    assert errors == []
    assert result["migrated"] and result["skipped"] == []  # no topics/family.md appeared mid-step
    assert times["saved"] > times["migrated"]  # the save waited for the migration
    family = store.load(paths.data_dir, "family")
    assert "Saved by an app during the migration" in family.facts()
    assert len(family.facts()) > 1  # the migrated facts are still there too
    assert not (paths.data_dir / "modules").exists()


def test_lock_is_released_when_a_step_fails(paths, monkeypatch):
    _to_v1(paths)

    def broken(p):
        raise store.VeilkeepError("step failed")

    monkeypatch.setitem(migrate.STEPS, 1, broken)
    with pytest.raises(store.VeilkeepError, match="step failed"):
        migrate.migrate(paths)
    with store.write_lock(paths.state_dir, timeout=0.5):  # free again
        pass
    api.remember(paths, "core", "Still writable after a failed migration", keep=[])


def test_migrate_gives_up_with_a_clear_message_while_another_write_holds_the_lock(paths):
    _to_v1(paths)
    with store.write_lock(paths.state_dir):
        with pytest.raises(store.VeilkeepError, match="Nothing was migrated.*veilkeep migrate"):
            migrate.migrate(paths, timeout=0.2)
    assert (paths.data_dir / "modules").exists()
    assert not (paths.state_dir / "backups").exists()
    assert migrate.migrate(paths)["migrated"]  # works once the lock is free


def test_final_check_fix_does_not_deadlock_and_is_recorded(paths):
    _to_v1(paths)
    (paths.data_dir / "modules" / "family.md").write_text(
        "# Family\n\n## People\n\n- Robin Example likes tea\n", encoding="utf-8")
    result = migrate.migrate(paths, timeout=5)
    assert result["tokenized"]
    sources = {e["source"] for e in history.entries(paths)}
    assert {"migrate", "check --fix"} <= sources


def test_undo_stops_at_a_migration(paths):
    _to_v1(paths)
    migrate.migrate(paths)
    migrated = store.topic_path(paths.data_dir, "family").read_text(encoding="utf-8")
    assert history.undoable(paths, "family") == []
    api.remember(paths, "family", "Saved after the migration")
    assert history.undo(paths, "family")["source"] == "remember"  # later changes undo as usual
    for force in (False, True):
        with pytest.raises(store.VeilkeepError, match="stops at a data migration.*backups"):
            history.undo(paths, "family", force=force)
    assert store.topic_path(paths.data_dir, "family").read_text(encoding="utf-8") == migrated
    assert all(e["source"] != "migrate" for e in history.undoable(paths))
