import subprocess
import sys

import pytest

from veilkeep import guard


@pytest.fixture
def repo(tmp_path, monkeypatch):
    work = tmp_path / "repo"
    work.mkdir()
    for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
        subprocess.run(["git", *cmd], cwd=work, check=True)
    monkeypatch.chdir(work)
    return work


def stage(repo, name, data):
    target = repo / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data if isinstance(data, bytes) else data.encode())
    subprocess.run(["git", "add", name], cwd=repo, check=True)


@pytest.fixture
def configured(paths, monkeypatch):
    monkeypatch.setenv("VEILKEEP_DATA_DIR", str(paths.data_dir))
    monkeypatch.setenv("VEILKEEP_VAULT_DIR", str(paths.vault_dir))
    return paths


def test_blocks_a_commit_containing_a_vault_value(repo, configured):
    stage(repo, "notes.md", "dinner with Robin Example tonight")
    ok, messages = guard.check_files()
    assert not ok and any("notes.md" in m and "PARTNER" in m for m in messages)


def test_finds_values_inside_binary_files(repo, configured):
    stage(repo, "blob.bin", b"\x00\xff\xfe Robin Example \x00\x01")
    ok, _ = guard.check_files()
    assert not ok


def test_clean_commit_passes(repo, configured):
    stage(repo, "notes.md", "dinner with {{PARTNER}} tonight")
    assert guard.check_files()[0] is True


def test_fails_closed_when_the_configured_vault_is_unreadable(repo, configured):
    configured.vault_file.write_text("- not\n- a mapping\n", encoding="utf-8")
    stage(repo, "notes.md", "hello")
    ok, messages = guard.check_files()
    assert not ok and any("unreadable" in m for m in messages)


def test_fails_closed_when_the_configured_vault_file_is_missing(repo, configured):
    configured.vault_file.unlink()
    stage(repo, "notes.md", "hello")
    assert guard.check_files()[0] is False


def test_unconfigured_only_warns_unless_strict(repo, monkeypatch, tmp_path):
    monkeypatch.setenv("VEILKEEP_CONFIG", str(tmp_path / "none.toml"))
    stage(repo, "notes.md", "hello")
    ok, messages = guard.check_files()
    assert ok and any(m.startswith("warning") for m in messages)
    assert guard.check_files(strict=True)[0] is False


def test_blocks_real_tokens_yaml_and_conflict_files(repo, configured):
    stage(repo, "vault/tokens.yaml", "A: b")
    stage(repo, "x.sync-conflict-2026.md", "hi")
    ok, messages = guard.check_files()
    assert not ok and len([m for m in messages if "must never" in m]) == 2


def test_ci_mode_scans_tracked_files_with_a_vault_file(repo, configured, tmp_path):
    stage(repo, "docs/a.md", "met Robin Example")
    ok, messages = guard.check_files(everything=True, strict=True, vault_file=str(configured.vault_file))
    assert not ok and any("docs/a.md" in m for m in messages)


def test_cli_exit_codes(repo, configured):
    stage(repo, "a.md", "Robin Example")
    bad = subprocess.run([sys.executable, "-m", "veilkeep.guard"], capture_output=True, text=True)
    assert bad.returncode == 1 and "Robin" not in bad.stderr
