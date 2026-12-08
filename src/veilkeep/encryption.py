"""Optional vault encryption: `tokens.yaml.age`, an age file whose key lives in the OS keychain.

Off by default. `veilkeep init --encrypt-vault` turns it on, `--decrypt-vault` turns it off.
Needs the `veilkeep[encrypt]` extra (pyrage for age, keyring for the OS keychain); both are
imported only when an encrypted vault is actually used, so a plaintext install never needs them.

The age identity (private key) is stored in the keychain under service `veilkeep`, one entry
per vault folder, so two vaults on one device never share a key by accident.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from veilkeep.store import VeilkeepError, atomic_write

SUFFIX = ".age"
KEYCHAIN_SERVICE = "veilkeep"
INSTALL_HINT = "install the optional extra: `uv tool install 'veilkeep[encrypt]'` (or `pip install 'veilkeep[encrypt]'`)"


def encrypted_path(vault_file: Path) -> Path:
    """`tokens.yaml` -> `tokens.yaml.age` (an encrypted path is returned unchanged)."""
    return vault_file if is_encrypted(vault_file) else vault_file.with_name(vault_file.name + SUFFIX)


def plaintext_path(vault_file: Path) -> Path:
    """`tokens.yaml.age` -> `tokens.yaml` (a plaintext path is returned unchanged)."""
    return vault_file.with_name(vault_file.name.removesuffix(SUFFIX)) if is_encrypted(vault_file) else vault_file


def is_encrypted(vault_file: Path) -> bool:
    return vault_file.name.endswith(SUFFIX)


def keychain_entry(vault_file: Path) -> str:
    """The keychain account name for a vault: one per vault folder (absolute path)."""
    return f"vault-identity:{vault_file.resolve().parent}"


def _pyrage() -> Any:
    try:
        import pyrage
    except ImportError:
        raise VeilkeepError(f"the vault is encrypted, but age support is not installed: {INSTALL_HINT}") from None
    return pyrage


def _keyring() -> Any:
    try:
        import keyring
    except ImportError:
        raise VeilkeepError(f"the vault is encrypted, but keychain support is not installed: {INSTALL_HINT}") from None
    return keyring


def available() -> bool:
    try:
        _pyrage()
        _keyring()
    except VeilkeepError:
        return False
    return True


def generate_identity() -> str:
    """A new age X25519 identity, as its `AGE-SECRET-KEY-1...` text."""
    return str(_pyrage().x25519.Identity.generate())


def _parse(identity: str) -> Any:
    pyrage = _pyrage()
    try:
        return pyrage.x25519.Identity.from_str(identity.strip())
    except pyrage.IdentityError as exc:
        raise VeilkeepError(f"not a valid age identity ({exc}); expected a line starting with AGE-SECRET-KEY-1") from None


def read_identity_file(path: Path) -> str:
    """The first `AGE-SECRET-KEY-1...` line of a file (age-keygen output works as is)."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        raise VeilkeepError(f"can't read identity file {path} ({exc})") from None
    for line in lines:
        if line.strip().startswith("AGE-SECRET-KEY-1"):
            identity = line.strip()
            _parse(identity)
            return identity
    raise VeilkeepError(f"{path} has no line starting with AGE-SECRET-KEY-1")


def load_identity(vault_file: Path) -> str | None:
    """The identity stored in the keychain for this vault, or None."""
    keyring = _keyring()
    try:
        return keyring.get_password(KEYCHAIN_SERVICE, keychain_entry(vault_file))
    except keyring.errors.KeyringError as exc:
        raise VeilkeepError(f"can't read the OS keychain ({exc})") from None


def store_identity(vault_file: Path, identity: str) -> None:
    _parse(identity)
    keyring = _keyring()
    try:
        keyring.set_password(KEYCHAIN_SERVICE, keychain_entry(vault_file), identity.strip())
    except keyring.errors.KeyringError as exc:
        raise VeilkeepError(f"can't write to the OS keychain ({exc})") from None


def _require_identity(vault_file: Path) -> Any:
    identity = load_identity(vault_file)
    if not identity:
        raise VeilkeepError(
            f"{vault_file} is encrypted, but this device's keychain has no key for it "
            f"(entry {KEYCHAIN_SERVICE!r} / {keychain_entry(vault_file)!r}). "
            "Import it with `veilkeep init --encrypt-vault --identity-file PATH`; see docs/setup.md."
        )
    return _parse(identity)


def _ciphertext(vault_file: Path) -> bytes:
    """The file's bytes; armored text gets LF line endings back (text-mode writes on Windows,
    editors and sync tools can turn them into CRLF, which the age armor parser rejects)."""
    data = vault_file.read_bytes()
    return data.replace(b"\r\n", b"\n") if data.lstrip().startswith(b"-----BEGIN AGE") else data


def decrypt_file(vault_file: Path) -> str:
    """The plaintext of an encrypted vault, using the key from the keychain."""
    pyrage = _pyrage()
    identity = _require_identity(vault_file)
    try:
        data = pyrage.decrypt(_ciphertext(vault_file), [identity])
    except pyrage.DecryptError as exc:
        raise VeilkeepError(f"can't decrypt {vault_file} with the key in this device's keychain ({exc})") from None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise VeilkeepError(f"{vault_file} decrypted to something that isn't UTF-8 text") from None


def encrypt_to_file(vault_file: Path, text: str) -> None:
    """Encrypt `text` to the keychain key's public half; written atomically, ASCII-armored, mode 600."""
    pyrage = _pyrage()
    identity = _require_identity(vault_file)
    armored = pyrage.encrypt(text.encode("utf-8"), [identity.to_public()], armored=True)
    atomic_write(vault_file, armored.decode("ascii"), mode=0o600)


def _verify(vault_file: Path, identity: str) -> None:
    """Fail unless `identity` opens the existing encrypted vault."""
    pyrage = _pyrage()
    try:
        pyrage.decrypt(_ciphertext(vault_file), [_parse(identity)])
    except pyrage.DecryptError:
        raise VeilkeepError(f"that key does not open {vault_file}; nothing was changed") from None


def enable(paths: Any, identity_file: Path | None = None) -> dict:
    """Turn encryption on for the configured vault (or import the key on another device).

    - Already encrypted: stores the key from `identity_file` in this device's keychain after
      checking that it opens the vault. Without a file, only checks that the keychain key works.
    - Plaintext: uses the key from `identity_file`, the keychain, or a new one; writes
      `tokens.yaml.age` through `Vault.save`, checks it reads back identically, then removes
      `tokens.yaml`.

    Returns {"encrypted": bool (newly), "generated": identity text or None, "vault": path}.
    """
    from veilkeep.store import write_lock
    from veilkeep.vault import Vault

    if paths.vault_dir is None:
        raise VeilkeepError("no vault_dir configured: run `veilkeep init --vault-dir PATH` first")
    plain = paths.vault_dir / "tokens.yaml"
    enc = encrypted_path(plain)
    _pyrage(), _keyring()  # fail early, before touching anything, when the extra is missing
    with write_lock(paths.state_dir):
        given = read_identity_file(identity_file) if identity_file is not None else None
        if enc.exists():
            if plain.exists():
                raise VeilkeepError(f"both {plain} and {enc} exist: keep one (compare them first), then re-run")
            identity = given or load_identity(enc)
            if not identity:
                raise VeilkeepError(f"{enc} is encrypted and this device has no key for it: pass --identity-file PATH")
            _verify(enc, identity)
            store_identity(enc, identity)
            return {"encrypted": False, "generated": None, "vault": enc}
        identity = given or load_identity(enc)
        generated = None
        if not identity:
            identity = generated = generate_identity()
        store_identity(enc, identity)
        vault = Vault(plain)
        before = dict(vault.values)
        vault.path = enc
        vault.save()
        if Vault(enc).values != before:
            enc.unlink(missing_ok=True)
            raise VeilkeepError(f"the encrypted copy did not read back identically; {plain} was left as it was")
        plain.unlink(missing_ok=True)
        return {"encrypted": True, "generated": generated, "vault": enc}


def disable(paths: Any) -> dict:
    """Turn encryption off: write `tokens.yaml` from `tokens.yaml.age`, check it, remove the `.age` file.

    The key stays in the keychain (old backups and other devices' copies may still need it).
    """
    from veilkeep.store import write_lock
    from veilkeep.vault import Vault

    if paths.vault_dir is None:
        raise VeilkeepError("no vault_dir configured")
    plain = paths.vault_dir / "tokens.yaml"
    enc = encrypted_path(plain)
    with write_lock(paths.state_dir):
        if not enc.exists():
            raise VeilkeepError(f"the vault is not encrypted ({enc} does not exist); nothing to do")
        if plain.exists():
            raise VeilkeepError(f"both {plain} and {enc} exist: keep one (compare them first), then re-run")
        vault = Vault(enc)
        before = dict(vault.values)
        vault.path = plain
        vault.save()
        if Vault(plain).values != before:
            plain.unlink(missing_ok=True)
            raise VeilkeepError(f"the plaintext copy did not read back identically; {enc} was left as it was")
        enc.unlink()
        return {"vault": plain, "keychain_entry": keychain_entry(enc)}
