"""Optional vault encryption (`veilkeep[encrypt]`): real age via pyrage, an in-memory fake keychain."""

from __future__ import annotations

import subprocess

import pytest

pytest.importorskip("pyrage")
pytest.importorskip("keyring")

from veilkeep import api, check, cli, config, doctor, encryption, guard, migrate  # noqa: E402
from veilkeep.store import VeilkeepError  # noqa: E402
from veilkeep.vault import Vault  # noqa: E402


def run(capsys, *argv):
    try:
        cli.main(list(argv))
        code = 0
    except SystemExit as exc:
        code = exc.code or 0
    out = capsys.readouterr()
    return code, out.out, out.err


def dirs(paths) -> list[str]:
    return ["--data-dir", str(paths.data_dir), "--vault-dir", str(paths.vault_dir), "--state-dir", str(paths.state_dir)]


def encrypt(paths) -> dict:
    return encryption.enable(paths)


def plain(paths):
    return paths.vault_dir / "tokens.yaml"


def enc(paths):
    return paths.vault_dir / "tokens.yaml.age"


def test_plaintext_stays_the_default(paths, fake_keyring):
    assert paths.vault_file == plain(paths)
    vault = Vault(paths.vault_file)
    vault.add("NEIGHBOUR", "Fake Neighbour Person")
    vault.save()
    assert "Fake Neighbour Person" in plain(paths).read_text(encoding="utf-8")
    assert not enc(paths).exists() and fake_keyring.entries == {}


def test_encrypt_round_trips_and_removes_the_plaintext(paths, fake_keyring):
    before = dict(Vault(paths.vault_file).values)
    result = encrypt(paths)
    assert result["encrypted"] and result["generated"].startswith("AGE-SECRET-KEY-1")
    assert not plain(paths).exists() and enc(paths).exists()
    assert paths.vault_file == enc(paths)
    raw = enc(paths).read_text(encoding="utf-8")
    assert raw.startswith("-----BEGIN AGE ENCRYPTED FILE-----") and "Robin Example" not in raw
    assert list(fake_keyring.entries.values()) == [result["generated"]]
    assert Vault(paths.vault_file).values == before
    # Save after a change, then load again.
    vault = Vault(paths.vault_file)
    vault.add("NEIGHBOUR", "Fake Neighbour Person")
    vault.save()
    assert "Fake Neighbour Person" not in enc(paths).read_text(encoding="utf-8")
    assert Vault(paths.vault_file).values["NEIGHBOUR"] == "Fake Neighbour Person"


def test_crlf_line_endings_still_decrypt(paths):
    encrypt(paths)
    raw = enc(paths).read_bytes().replace(b"\r\n", b"\n")
    enc(paths).write_bytes(raw.replace(b"\n", b"\r\n"))
    assert "PARTNER" in Vault(paths.vault_file).values


def test_decrypt_turns_it_off_and_keeps_the_key(paths, fake_keyring):
    before = dict(Vault(paths.vault_file).values)
    encrypt(paths)
    encryption.disable(paths)
    assert plain(paths).exists() and not enc(paths).exists()
    assert Vault(paths.vault_file).values == before
    assert len(fake_keyring.entries) == 1
    # Turning it on again reuses the stored key and prints nothing secret.
    assert encrypt(paths)["generated"] is None


def test_api_check_and_migrate_work_on_an_encrypted_vault(paths):
    encrypt(paths)
    result = api.remember(paths, "Family", "robin example started yoga", section="Partner",
                          new_names={"YOGA_TEACHER": "Fake Teacher Name"})
    assert "{{PARTNER}}" in str(api.read(paths, "family"))
    assert Vault(paths.vault_file).values["YOGA_TEACHER"] == "Fake Teacher Name"
    assert result
    out = api.write_for_real(paths, "Hi {{PARTNER}}", to="file", name="note")
    assert open(out["written_to"], encoding="utf-8").read() == "Hi Robin Example"
    assert check.check(paths)["ok"]
    assert not migrate.needs_migration(paths)


def test_export_with_vault_copies_the_encrypted_file(paths, tmp_path):
    from veilkeep import export

    encrypt(paths)
    result = export.export(paths, tmp_path / "out", with_vault=True)
    copied = tmp_path / "out" / "vault" / "tokens.yaml.age"
    assert result["vault"] and copied.read_text(encoding="utf-8").startswith("-----BEGIN AGE ENCRYPTED FILE-----")


def test_another_device_imports_the_key_from_a_file(paths, fake_keyring, tmp_path):
    identity = encrypt(paths)["generated"]
    fake_keyring.entries.clear()  # a second device: same synced vault, empty keychain
    with pytest.raises(VeilkeepError, match="no key for it"):
        Vault(paths.vault_file)
    wrong = tmp_path / "wrong.txt"
    wrong.write_text(encryption.generate_identity() + "\n", encoding="utf-8")
    with pytest.raises(VeilkeepError, match="does not open"):
        encryption.enable(paths, wrong)
    assert fake_keyring.entries == {}
    key = tmp_path / "key.txt"
    key.write_text(f"# created: by age-keygen\n# public key: age1fake\n{identity}\n", encoding="utf-8")
    result = encryption.enable(paths, key)
    assert not result["encrypted"] and result["generated"] is None
    assert "PARTNER" in Vault(paths.vault_file).values


def test_bad_identity_file_is_a_clear_error(paths, tmp_path):
    bad = tmp_path / "bad.txt"
    bad.write_text("not a key\n", encoding="utf-8")
    with pytest.raises(VeilkeepError, match="AGE-SECRET-KEY-1"):
        encryption.enable(paths, bad)
    assert plain(paths).exists() and not enc(paths).exists()


def test_both_files_present_is_refused(paths):
    encrypt(paths)
    plain(paths).write_text("PARTNER: Fake Leftover\n", encoding="utf-8")
    with pytest.raises(VeilkeepError, match="both"):
        encryption.disable(paths)
    with pytest.raises(VeilkeepError, match="both"):
        encrypt(paths)


def test_missing_extra_is_a_clear_error(paths, monkeypatch):
    encrypt(paths)
    import builtins

    real_import = builtins.__import__

    def no_pyrage(name, *args, **kwargs):
        if name == "pyrage":
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_pyrage)
    with pytest.raises(VeilkeepError, match=r"veilkeep\[encrypt\]"):
        Vault(paths.vault_file)
    assert not encryption.available()


def test_keychain_entry_is_per_vault_folder(tmp_path):
    a = encryption.keychain_entry(tmp_path / "a" / "tokens.yaml.age")
    b = encryption.keychain_entry(tmp_path / "b" / "tokens.yaml.age")
    assert a != b and a.startswith("vault-identity:")
    assert a == encryption.keychain_entry(tmp_path / "a" / "tokens.yaml")


def test_cli_init_encrypt_prints_the_key_once_then_decrypts(capsys, paths, fake_keyring):
    code, out, err = run(capsys, *dirs(paths), "init", "--encrypt-vault")
    assert code == 0, err
    key = next(iter(fake_keyring.entries.values()))
    assert "Vault encrypted" in out and key in out
    code, out, _ = run(capsys, *dirs(paths), "init", "--encrypt-vault")
    assert code == 0 and "already encrypted" in out and key not in out
    code, out, _ = run(capsys, *dirs(paths), "init")  # a plain re-run doesn't recreate tokens.yaml
    assert code == 0 and not plain(paths).exists()
    code, out, _ = run(capsys, *dirs(paths), "check")
    assert code == 0
    code, out, _ = run(capsys, *dirs(paths), "init", "--decrypt-vault")
    assert code == 0 and "Vault decrypted" in out and plain(paths).exists()


def test_cli_identity_file_needs_encrypt_vault(capsys, paths, tmp_path):
    code, _, err = run(capsys, *dirs(paths), "init", "--identity-file", str(tmp_path / "k.txt"))
    assert code == 1 and "--encrypt-vault" in err


def _encryption_findings(paths):
    overrides = {"data_dir": str(paths.data_dir), "vault_dir": str(paths.vault_dir), "state_dir": str(paths.state_dir)}
    return [f for f in doctor.doctor(overrides) if f.label == "encryption"]


def test_doctor_reports_encryption_status(paths, fake_keyring):
    assert [(f.status, f.detail.split(":")[0]) for f in _encryption_findings(paths)] == [(doctor.OK, "off")]
    encrypt(paths)
    found = _encryption_findings(paths)
    assert [f.status for f in found] == [doctor.OK] and found[0].detail.startswith("on:")
    assert next(iter(fake_keyring.entries.values())) not in found[0].detail
    fake_keyring.entries.clear()
    found = _encryption_findings(paths)
    assert [f.status for f in found] == [doctor.FAIL] and "--identity-file" in found[0].fix


def test_doctor_flags_a_stray_plaintext_vault(paths):
    encrypt(paths)
    plain(paths).write_text("PARTNER: Fake Leftover\n", encoding="utf-8")
    statuses = [f.status for f in _encryption_findings(paths)]
    assert statuses == [doctor.FAIL, doctor.OK]


def test_guard_checks_against_an_encrypted_vault(paths, tmp_path, monkeypatch):
    encrypt(paths)
    repo = tmp_path / "repo"
    repo.mkdir()
    for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
        subprocess.run(["git", *cmd], cwd=repo, check=True)
    monkeypatch.chdir(repo)
    monkeypatch.setenv(config.ENV_DATA, str(paths.data_dir))
    monkeypatch.setenv(config.ENV_VAULT, str(paths.vault_dir))
    (repo / "notes.md").write_text("met Robin Example today\n", encoding="utf-8")
    (repo / "tokens.yaml.age").write_text("-----BEGIN AGE ENCRYPTED FILE-----\n", encoding="utf-8")
    subprocess.run(["git", "add", "notes.md", "tokens.yaml.age"], cwd=repo, check=True)
    ok, messages = guard.check_files()
    assert not ok
    joined = "\n".join(messages)
    assert "PARTNER" in joined and "tokens.yaml.age" in joined
