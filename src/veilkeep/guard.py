"""Guard for repos that must never hold real vault values.

    python -m veilkeep.guard                 pre-commit: check staged files
    python -m veilkeep.guard --all           CI: check every tracked file
    python -m veilkeep.guard --strict        also fail when no vault can be checked
    python -m veilkeep.guard --vault-file F  read the vault from F (CI secret written to a temp file)

It blocks a real tokens.yaml (or tokens.yaml.age), Syncthing conflict files and any file containing a real vault
value. When a vault is configured but unreadable the check fails closed. Without a configured
vault it can only do the structural checks, so it warns (or fails under --strict).
`git commit --no-verify` skips a local hook; the CI mode is the backstop.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from veilkeep import config
from veilkeep.store import FormatError, VeilkeepError
from veilkeep.vault import Vault

FAKE_DATA_PREFIX = "examples/"  # the example vault holds fake values on purpose


def _git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def _paths(everything: bool) -> list[str]:
    if everything:
        raw = _git("ls-files", "-z").decode("utf-8", errors="replace")
        return [p for p in raw.split("\0") if p]
    out = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR").decode("utf-8", errors="replace")
    return [p for p in out.splitlines() if p]


def _content(path: str, everything: bool) -> str:
    if everything:
        data = Path(path).read_bytes()
    else:
        data = _git("show", f":{path}")
    return data.decode("utf-8", errors="replace")  # binary files are scanned too


def _load_vault(vault_file: str | None) -> tuple[Vault | None, list[str], list[str]]:
    """Returns (vault, errors, warnings)."""
    if vault_file:
        file = Path(vault_file)
        if not file.is_file():
            return None, [f"vault file {file} does not exist"], []
        try:
            return Vault(file), [], []
        except (VeilkeepError, OSError, ValueError) as exc:
            return None, [f"vault file {file} is unreadable ({exc})"], []
    try:
        paths = config.resolve(require_existing=False)
    except config.ConfigError as exc:
        return None, [], [f"leak check skipped, no vault configured ({exc})"]
    if paths.vault_file is None:
        return None, [], ["leak check skipped, no vault configured"]
    if not paths.vault_file.exists():
        return None, [f"a vault is configured but {paths.vault_file} does not exist, so leaks can't be checked"], []
    try:
        return Vault(paths.vault_file), [], []
    except FormatError as exc:
        return None, [f"the configured vault can't be checked ({exc}); refusing to continue"], []
    except (VeilkeepError, OSError, ValueError) as exc:
        return None, [f"a vault is configured but unreadable ({exc}); refusing to continue"], []


def check_files(*, everything: bool = False, strict: bool = False, vault_file: str | None = None) -> tuple[bool, list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        files = _paths(everything)
    except (subprocess.CalledProcessError, OSError) as exc:
        return False, [f"could not list files ({exc})"]

    for path in files:
        name = path.rsplit("/", 1)[-1]
        if ".sync-conflict-" in name or (name in ("tokens.yaml", "tokens.yaml.age") and not path.startswith(FAKE_DATA_PREFIX)):
            errors.append(f"{path}: vault or Syncthing conflict file must never be committed")

    vault, load_errors, load_warnings = _load_vault(vault_file)
    errors += load_errors
    warnings += load_warnings
    if vault is not None and not vault.values:
        warnings.append("leak check skipped, the vault is empty")
        vault = None

    if vault is None:
        if strict and not load_errors:
            errors.append("--strict: no vault to check against, so leaks can't be ruled out")
    else:
        for path in files:
            try:
                leaked = vault.leaks(_content(path, everything))
            except (subprocess.CalledProcessError, OSError):
                errors.append(f"{path}: could not be read, so it was not checked")
                continue
            if leaked:
                errors.append(f"{path}: contains real values for {', '.join(leaked)}")

    return not errors, errors + [f"warning: {w}" for w in warnings]


def main(argv: list[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    vault_file = None
    if "--vault-file" in args:
        index = args.index("--vault-file")
        vault_file = args[index + 1] if index + 1 < len(args) else None
        if vault_file is None:
            print("veilkeep guard: --vault-file needs a path", file=sys.stderr)
            raise SystemExit(2)
    ok, messages = check_files(everything="--all" in args, strict="--strict" in args, vault_file=vault_file)
    for message in messages:
        print(f"veilkeep guard: {message}", file=sys.stderr)
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
