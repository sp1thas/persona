"""Several AI apps can talk to persona at once: no write may be lost and no temp file may collide."""

import multiprocessing as mp
import os

import pytest

from veilkeep import api, store

PER_WORKER = 100


def _worker(paths, label):
    for i in range(PER_WORKER):
        api.remember(paths, "family", f"fact {label}-{i}")


def test_two_processes_lose_no_facts(paths):
    ctx = mp.get_context("spawn")  # same start method on every OS
    procs = [ctx.Process(target=_worker, args=(paths, label)) for label in ("a", "b")]
    for p in procs:
        p.start()
    for p in procs:
        p.join(timeout=300)
        assert p.exitcode == 0
    body = store.load(paths.data_dir, "family").body
    for label in ("a", "b"):
        for i in range(PER_WORKER):
            assert f"fact {label}-{i}" in body
    assert sum(1 for line in body.splitlines() if line.startswith("- fact ")) == 2 * PER_WORKER
    leftovers = [p.name for p in (paths.data_dir / "topics").iterdir() if p.name.endswith(store.TMP_SUFFIX)]
    assert leftovers == []


def test_temp_names_are_unique(tmp_path, monkeypatch):
    names = []
    real_replace = os.replace

    def spy(src, dst):
        names.append(os.path.basename(src))
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spy)
    for _ in range(5):
        store.atomic_write(tmp_path / "f.txt", "x")
    assert len(set(names)) == 5
    assert all(n.endswith(store.TMP_SUFFIX) and n.startswith(".f.txt.") for n in names)


def test_failed_write_leaves_no_temp_file(tmp_path, monkeypatch):
    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        store.atomic_write(tmp_path / "f.txt", "x")
    assert list(tmp_path.iterdir()) == []


def test_lock_times_out_with_a_clear_error(tmp_path):
    state = tmp_path / "state"
    with store.write_lock(state):
        with pytest.raises(store.VeilkeepError, match="another veilkeep write"):
            with store.write_lock(state, timeout=0.2):
                pass
