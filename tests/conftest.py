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


@pytest.fixture
def paths(tmp_path) -> config.Paths:
    """A copy of the example persona outside any git repo."""
    shutil.copytree(EXAMPLES / "data", tmp_path / "data")
    shutil.copytree(EXAMPLES / "vault", tmp_path / "vault")
    os.chmod(tmp_path / "vault", 0o700)
    os.chmod(tmp_path / "vault" / "tokens.yaml", 0o600)
    return config.resolve(
        data_dir=str(tmp_path / "data"),
        vault_dir=str(tmp_path / "vault"),
        state_dir=str(tmp_path / "state"),
    )
