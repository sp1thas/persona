"""Files and folders holding private data are created owner-only, with no looser window."""

import asyncio
import os
import shutil
import stat
from pathlib import Path

import pytest

from veilkeep import api, check, config, doctor, history, migrate, scaffold, server, store
from veilkeep.vault import Vault

pytestmark = pytest.mark.skipif(os.name != "posix", reason="needs POSIX permission bits")


@pytest.fixture(autouse=True)
def permissive_umask():
    """With umask 0 any file created without an explicit mode would be world-writable."""
    old = os.umask(0)
    yield
    os.umask(old)


def mode(path) -> int:
    return stat.S_IMODE(os.stat(path).st_mode)


def test_temp_file_has_final_mode_before_rename(tmp_path, monkeypatch):
    seen = {}
    real_replace = os.replace

    def spy(src, dst):
        seen["mode"] = mode(src)  # the temp file as it exists just before it becomes the target
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spy)
    store.atomic_write(tmp_path / "secret.txt", "x", mode=0o600)
    assert seen["mode"] == 0o600
    assert mode(tmp_path / "secret.txt") == 0o600


def test_leftover_loose_temp_file_is_not_reused(tmp_path):
    target = tmp_path / "secret.txt"
    leftover = target.with_name(f".{target.name}{store.TMP_SUFFIX}")
    leftover.write_text("old")
    os.chmod(leftover, 0o644)
    store.atomic_write(target, "new", mode=0o600)
    assert mode(target) == 0o600
    assert target.read_text() == "new"


def test_ensure_private_dir_creates_and_tightens(tmp_path):
    fresh = tmp_path / "a" / "b"
    store.ensure_private_dir(fresh)
    assert mode(fresh) == 0o700
    loose = tmp_path / "loose"
    loose.mkdir(mode=0o755)
    os.chmod(loose, 0o755)
    store.ensure_private_dir(loose)
    assert mode(loose) == 0o700


def test_vault_save_is_private(tmp_path):
    vault = Vault(tmp_path / "vault" / "tokens.yaml")
    vault.add("PARTNER", "Robin Example")
    vault.save()
    assert mode(tmp_path / "vault") == 0o700
    assert mode(vault.path) == 0o600


def test_outbox_and_state_are_private(paths):
    paths.vault_file.chmod(0o600)
    result = api.write_for_real(paths, "Hi {{PARTNER}}", to="file", name="greeting")
    assert mode(paths.state_dir) == 0o700
    assert mode(paths.state_dir / "outbox") == 0o700
    assert mode(result["written_to"]) == 0o600


def test_access_log_is_private(paths):
    overrides = {"data_dir": str(paths.data_dir), "vault_dir": str(paths.vault_dir), "state_dir": str(paths.state_dir)}
    mcp = server.build(overrides=overrides)
    asyncio.run(mcp.call_tool("read_persona", {}))
    assert mode(paths.state_dir) == 0o700
    assert mode(paths.state_dir / "access.jsonl") == 0o600


def test_config_file_is_private(tmp_path):
    cfg = tmp_path / "conf" / "config.toml"
    config.write_config(cfg, data_dir=tmp_path / "data")
    assert mode(cfg) == 0o600


FIXTURES = Path(__file__).resolve().parent / "data" / "format"


def loosen(paths) -> None:
    """Make the data folder and topic files group/world-readable, like files created before #93."""
    os.chmod(paths.data_dir, 0o755)
    os.chmod(paths.data_dir / "topics", 0o755)
    for topic in paths.data_dir.rglob("*.md"):
        os.chmod(topic, 0o644)


def test_init_creates_data_folder_and_topics_owner_only(tmp_path):
    paths = config.Paths(data_dir=tmp_path / "data", vault_dir=tmp_path / "vault", state_dir=tmp_path / "state", config_file=tmp_path / "config.toml")
    scaffold.init(paths)
    assert mode(paths.data_dir) == 0o700
    assert mode(paths.data_dir / "topics") == 0o700
    topics = list(paths.data_dir.rglob("*.md"))
    assert topics and all(mode(t) == 0o600 for t in topics)
    assert check.loose_data_permissions(paths) == []


def test_init_tightens_an_existing_data_folder(tmp_path):
    (tmp_path / "data").mkdir(mode=0o755)
    os.chmod(tmp_path / "data", 0o755)
    scaffold.init(config.Paths(data_dir=tmp_path / "data", vault_dir=None, state_dir=tmp_path / "state", config_file=tmp_path / "config.toml"))
    assert mode(tmp_path / "data") == 0o700


def test_new_and_rewritten_topics_are_owner_only(paths):
    loosen(paths)
    api.remember(paths, "brand-new-topic", "{{PARTNER}} likes chess")  # a new file
    assert mode(store.topic_path(paths.data_dir, "brand-new-topic")) == 0o600
    api.remember(paths, "family", "{{PARTNER}} likes tea")  # a rewritten one
    assert mode(store.topic_path(paths.data_dir, "family")) == 0o600
    history.undo(paths, "family")  # restore writes too
    assert mode(store.topic_path(paths.data_dir, "family")) == 0o600


def test_first_topic_creates_owner_only_folders(tmp_path):
    data = tmp_path / "fresh"
    topic = store.new_topic(data, "family", private=False)
    store.save(topic)
    assert mode(data) == 0o700
    assert mode(data / "topics") == 0o700
    assert mode(topic.path) == 0o600


def test_check_reports_loose_data_and_fix_repairs_it(paths):
    loosen(paths)
    result = check.check(paths)
    assert not result["ok"]
    loose = [p for p in result["problems"] if "by other users" in p]
    assert any(str(paths.data_dir) in p and "opened" in p for p in loose)
    assert any("family.md" in p and "check --fix" in p for p in loose)

    fixed = check.check(paths, fix=True)["fixed"]
    assert any("owner-only" in f for f in fixed)
    assert mode(paths.data_dir) == 0o700
    assert mode(paths.data_dir / "topics") == 0o700
    assert all(mode(t) == 0o600 for t in paths.data_dir.rglob("*.md"))
    assert check.check(paths)["ok"]


def test_doctor_warns_about_loose_data(paths):
    loosen(paths)
    findings = [f for f in doctor._permissions(paths) if f.label == "data permissions"]
    assert len(findings) == 1 and findings[0].status == doctor.WARN
    assert "check --fix" in findings[0].fix
    check.check(paths, fix=True)
    assert [f.status for f in doctor._permissions(paths)] == [doctor.OK]


def test_migrate_leaves_data_and_backup_owner_only(tmp_path):
    shutil.copytree(FIXTURES / "v1" / "data", tmp_path / "data")
    os.chmod(tmp_path / "data", 0o755)
    (tmp_path / "vault").mkdir(mode=0o700)
    shutil.copyfile(FIXTURES / "v1" / "vault.yaml", tmp_path / "vault" / "tokens.yaml")
    os.chmod(tmp_path / "vault" / "tokens.yaml", 0o600)
    paths = config.Paths(data_dir=tmp_path / "data", vault_dir=tmp_path / "vault", state_dir=tmp_path / "state", config_file=tmp_path / "config.toml")
    result = migrate.migrate(paths)
    assert check.loose_data_permissions(paths) == []
    backup = Path(result["backup"])
    assert mode(backup) == 0o700 and mode(backup / "data") == 0o700
