"""Data format markers (`format:` in topic files and the vault) and the migration framework."""

from __future__ import annotations

import asyncio

import pytest

from veilkeep import check, cli, guard, migrate, server, store, vault
from veilkeep.store import FormatError, Topic
from veilkeep.vault import Vault

NEWER = store.FORMAT_VERSION + 1


def _call(paths, tool, **kwargs):
    overrides = {"data_dir": str(paths.data_dir), "vault_dir": str(paths.vault_dir), "state_dir": str(paths.state_dir)}
    result = asyncio.run(server.build(overrides=overrides).call_tool(tool, kwargs))
    return "\n".join(block.text for block in result.content)


def _family(paths):
    return paths.data_dir / "topics" / "family.md"


# --- topic files ---------------------------------------------------------------------


def test_files_without_a_marker_load_as_the_baseline(paths):
    text = _family(paths).read_text(encoding="utf-8")
    assert "format:" not in text  # the examples predate the marker
    assert store.load(paths.data_dir, "family").facts()
    assert migrate.data_format(paths) == store.FORMAT_VERSION
    assert not migrate.needs_migration(paths)


def test_saving_adds_the_marker_and_keeps_it_out_of_meta(paths):
    topic = store.load(paths.data_dir, "finance")
    meta = dict(topic.meta)
    store.save(topic)
    text = topic.path.read_text(encoding="utf-8")
    assert text.startswith(f"---\nformat: {store.FORMAT_VERSION}\n")
    assert store.load(paths.data_dir, "finance").meta == meta
    core = store.load(paths.data_dir, "core")
    store.save(core)
    assert store.load(paths.data_dir, "core").meta == {}


def test_remember_writes_the_marker(paths):
    assert _call(paths, "remember", topic="family", fact="Likes long walks").startswith("Saved")
    assert f"format: {store.FORMAT_VERSION}" in _family(paths).read_text(encoding="utf-8")


def test_newer_topic_is_refused_with_a_clear_message(paths):
    _family(paths).write_text(f"---\nformat: {NEWER}\n---\n# Family\n\n- x\n", encoding="utf-8")
    with pytest.raises(FormatError, match=rf"data format {NEWER}.*upgrade veilkeep"):
        store.load(paths.data_dir, "family")
    assert _call(paths, "read_persona").startswith("Can't read:")
    assert f"data format {NEWER}" in _call(paths, "read_persona", topic="family")
    assert _call(paths, "remember", topic="family", fact="y").startswith("Not saved:")
    report = check.check(paths)
    assert not report["ok"] and any(f"data format {NEWER}" in p for p in report["problems"])


def test_older_marked_topic_points_to_migrate(paths):
    _family(paths).write_text("---\nformat: 1\n---\n# Family\n", encoding="utf-8")
    with pytest.raises(FormatError, match="veilkeep migrate"):
        store.load(paths.data_dir, "family")


@pytest.mark.parametrize("marker", ["abc", "true", "2.5", "-1", "0"])
def test_invalid_marker_is_refused(paths, marker):
    _family(paths).write_text(f"---\nformat: {marker}\n---\n# Family\n", encoding="utf-8")
    with pytest.raises(FormatError, match="not a format version"):
        store.load(paths.data_dir, "family")


# --- vault ---------------------------------------------------------------------------


def test_vault_without_marker_loads_and_save_adds_it(paths):
    assert "format:" not in paths.vault_file.read_text(encoding="utf-8")
    v = Vault(paths.vault_file)
    before = dict(v.values)
    v.save()
    text = paths.vault_file.read_text(encoding="utf-8")
    assert f"\nformat: {store.FORMAT_VERSION}\n" in text
    again = Vault(paths.vault_file)
    assert again.values == before and "format" not in again.values
    assert vault.vault_format(paths.vault_file) == store.FORMAT_VERSION


def test_empty_vault_saves_valid_yaml(tmp_path):
    v = Vault(tmp_path / "vault" / "tokens.yaml")
    v.add("PARTNER", "Robin Example")
    v._raw.clear()
    v.values.clear()
    v.save()
    assert Vault(v.path).values == {}


def test_non_numeric_format_entry_stays_an_entry(tmp_path):
    path = tmp_path / "tokens.yaml"
    path.write_text("PARTNER: Robin Example\nformat: plain text\n", encoding="utf-8")
    assert Vault(path).values == {"PARTNER": "Robin Example", "format": "plain text"}


def test_newer_vault_is_refused_everywhere(paths):
    text = paths.vault_file.read_text(encoding="utf-8")
    paths.vault_file.write_text(text + f"format: {NEWER}\n", encoding="utf-8")
    with pytest.raises(FormatError, match=rf"data format {NEWER}"):
        Vault(paths.vault_file)
    assert f"data format {NEWER}" in _call(paths, "remember", topic="family", fact="z")
    with pytest.raises(FormatError):
        migrate.migrate(paths)
    assert paths.vault_file.read_text(encoding="utf-8") == text + f"format: {NEWER}\n"


def test_guard_explains_a_newer_vault(paths, tmp_path, monkeypatch):
    import subprocess

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    monkeypatch.chdir(repo)
    monkeypatch.setenv("VEILKEEP_DATA_DIR", str(paths.data_dir))
    monkeypatch.setenv("VEILKEEP_VAULT_DIR", str(paths.vault_dir))
    paths.vault_file.write_text(f"PARTNER: Robin Example\nformat: {NEWER}\n", encoding="utf-8")
    ok, messages = guard.check_files()
    assert not ok and any("can't be checked" in m and f"data format {NEWER}" in m for m in messages)


# --- migration framework -------------------------------------------------------------


def test_cli_migrate_refuses_newer_files(capsys, paths):
    _family(paths).write_text(f"---\nformat: {NEWER}\n---\n# Family\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        cli.main(["migrate", "--data-dir", str(paths.data_dir), "--vault-dir", str(paths.vault_dir),
                  "--state-dir", str(paths.state_dir)])
    assert f"data format {NEWER}" in capsys.readouterr().err
    assert not (paths.state_dir / "backups").exists()


@pytest.fixture
def format_3(monkeypatch):
    """Pretend a format 3 exists: topics gain a `summary` key, the vault only its marker."""
    calls: list[int] = []

    def step_2_to_3(paths):
        calls.append(2)
        for name in store.topic_names(paths.data_dir):
            path = store.topic_path(paths.data_dir, name)
            meta, body = store.parse(path.read_text(encoding="utf-8"))
            meta.pop(store.FORMAT_KEY, None)
            meta["summary"] = "migrated"
            store.save(Topic(name=name, path=path, meta=meta, body=body))
        if paths.vault_file is not None and paths.vault_file.exists():
            Vault(paths.vault_file).save()  # loads format 2, writes marker 3
        return {}

    original = migrate.STEPS[1]

    def step_1_to_2(paths):
        calls.append(1)
        return original(paths)

    monkeypatch.setattr(store, "FORMAT_VERSION", 3)
    monkeypatch.setattr(migrate, "STEPS", {1: step_1_to_2, 2: step_2_to_3})
    return calls


def test_older_files_migrate_in_place_with_a_backup(paths, format_3):
    family_before = _family(paths).read_text(encoding="utf-8")
    vault_before = paths.vault_file.read_text(encoding="utf-8")
    with pytest.raises(FormatError, match="veilkeep migrate"):
        store.load(paths.data_dir, "family")
    assert migrate.needs_migration(paths) and migrate.data_format(paths) == 2

    result = migrate.migrate(paths)

    assert format_3 == [2]
    assert result["migrated"] and (result["from_format"], result["to_format"]) == (2, 3)
    family = store.load(paths.data_dir, "family")
    assert family.meta["summary"] == "migrated"
    assert _family(paths).read_text(encoding="utf-8").startswith("---\nformat: 3\n")
    assert vault.vault_format(paths.vault_file) == 3
    backup = paths.state_dir / "backups"
    (only,) = backup.iterdir()
    assert only.name.startswith("v2-")
    assert (only / "data" / "topics" / "family.md").read_text(encoding="utf-8") == family_before
    assert (only / "vault" / "tokens.yaml").read_text(encoding="utf-8") == vault_before
    assert migrate.migrate(paths) == {"migrated": False}


def test_steps_run_in_order_from_the_first_layout(paths, format_3):
    data = paths.data_dir
    (data / "topics").rename(data / "modules")
    (data / "inbox").mkdir()
    assert migrate.data_format(paths) == 1

    result = migrate.migrate(paths)

    assert format_3 == [1, 2]
    assert (result["from_format"], result["to_format"]) == (1, 3)
    assert not (data / "modules").exists()
    assert store.load(data, "family").meta["summary"] == "migrated"


def test_missing_step_is_an_error(paths, monkeypatch):
    monkeypatch.setattr(store, "FORMAT_VERSION", 3)
    monkeypatch.setattr(migrate, "STEPS", {1: migrate.STEPS[1]})
    with pytest.raises(store.VeilkeepError, match="no migration step from data format 2 to 3"):
        migrate.migrate(paths)
    assert not (paths.state_dir / "backups").exists()


def test_hand_marked_format_1_files_are_restamped(paths):
    _family(paths).write_text("---\nformat: 1\n---\n# Family\n\n- Likes tea\n", encoding="utf-8")
    paths.vault_file.write_text("PARTNER: Robin Example\nformat: 1\n", encoding="utf-8")
    assert migrate.data_format(paths) == 1

    result = migrate.migrate(paths)

    assert result["migrated"] and migrate.data_format(paths) == store.FORMAT_VERSION
    assert store.load(paths.data_dir, "family").facts() == ["Likes tea"]
    assert Vault(paths.vault_file).values == {"PARTNER": "Robin Example"}
    (only,) = (paths.state_dir / "backups").iterdir()
    assert (only / "vault" / "tokens.yaml").exists()
