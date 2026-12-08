"""The demo script (demo/vk.py) still tells the story the GIF shows, against the fake persona."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

VK = Path(__file__).resolve().parents[1] / "demo" / "vk.py"


def load_vk():
    spec = importlib.util.spec_from_file_location("vk_demo", VK)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def vk(paths, monkeypatch):
    monkeypatch.setenv("VEILKEEP_DATA_DIR", str(paths.data_dir))
    monkeypatch.setenv("VEILKEEP_VAULT_DIR", str(paths.vault_dir))
    monkeypatch.setenv("VEILKEEP_STATE_DIR", str(paths.state_dir))
    return load_vk()


def test_demo_story(vk, paths, capsys):
    def run(*argv: str) -> str:
        vk.main(list(argv))
        return capsys.readouterr().out

    assert "{{PARTNER}}" in run("read", "family")
    assert "no topic 'family'" in run("--work", "read", "family")
    saved = run("remember", "family", "Robin Example's birthday is 12 May")
    assert "{{PARTNER}}'s birthday is 12 May" in saved and "Robin" not in saved
    assert "{{PARTNER}}'s birthday" in (paths.data_dir / "topics" / "family.md").read_text()
    written = run("write", "Happy birthday {{PARTNER}}! Love, {{CHILD_1}}", "card")
    assert "Robin" not in written
    card = (paths.state_dir / "outbox" / "card.txt").read_text().strip()
    assert card == "Happy birthday Robin Example! Love, Sam Example"


def test_demo_refuses_paths_outside_temp(vk, monkeypatch):
    monkeypatch.setenv("VEILKEEP_CONFIG", str(Path.home() / ".config" / "veilkeep" / "config.toml"))
    with pytest.raises(SystemExit, match="VEILKEEP_CONFIG"):
        vk.main(["read"])
