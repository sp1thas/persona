"""Files and folders holding private data are created owner-only, with no looser window."""

import asyncio
import os
import stat

import pytest

from veilkeep import api, config, server, store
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
