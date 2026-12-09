import os
import shutil
from pathlib import Path

import pytest

from veilkeep import config

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    """Never touch the real config, data or state of the machine running the tests."""
    for var in (config.ENV_DATA, config.ENV_VAULT, config.ENV_STATE, config.ENV_DEVICE):
        monkeypatch.delenv(var, raising=False)
        monkeypatch.delenv("PERSONA_" + var.removeprefix("VEILKEEP_"), raising=False)
    monkeypatch.setenv(config.ENV_CONFIG, str(tmp_path / "config.toml"))


@pytest.fixture(autouse=True)
def fake_keyring():
    """Never touch the real OS keychain: every test gets an empty in-memory one (when keyring is installed)."""
    try:
        import keyring
        import keyring.backend
    except ImportError:
        yield None
        return

    class MemoryKeyring(keyring.backend.KeyringBackend):
        priority = 1  # type: ignore[assignment]

        def __init__(self):
            super().__init__()
            self.entries: dict[tuple[str, str], str] = {}

        def get_password(self, service, username):
            return self.entries.get((service, username))

        def set_password(self, service, username, password):
            self.entries[(service, username)] = password

        def delete_password(self, service, username):
            self.entries.pop((service, username), None)

    # Not restored afterwards on purpose: looking up the previous backend would load the real one.
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    yield backend


@pytest.fixture
def paths(tmp_path) -> config.Paths:
    """A copy of the example persona outside any git repo."""
    shutil.copytree(EXAMPLES / "data", tmp_path / "data")
    shutil.copytree(EXAMPLES / "vault", tmp_path / "vault")
    os.chmod(tmp_path / "vault", 0o700)
    os.chmod(tmp_path / "vault" / "tokens.yaml", 0o600)
    # Owner-only, as `veilkeep init` creates them (git checkouts are 0644/0755).
    for folder in (tmp_path / "data", tmp_path / "data" / "topics"):
        os.chmod(folder, 0o700)
    for topic in (tmp_path / "data").rglob("*.md"):
        os.chmod(topic, 0o600)
    return config.resolve(
        data_dir=str(tmp_path / "data"),
        vault_dir=str(tmp_path / "vault"),
        state_dir=str(tmp_path / "state"),
    )
