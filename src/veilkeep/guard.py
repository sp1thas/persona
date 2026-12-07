"""Pre-commit guard for this repo: block commits containing real vault values,
a real tokens.yaml, or Syncthing conflict files. Run as `python -m veilkeep.guard`."""

from __future__ import annotations

import subprocess
import sys

from veilkeep import config
from veilkeep.store import VeilkeepError
from veilkeep.vault import Vault

FAKE_DATA_PREFIX = "examples/"  # the example vault holds fake values on purpose


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout


def check_staged() -> tuple[bool, list[str]]:
    errors, warnings = [], []
    staged = [p for p in _git("diff", "--cached", "--name-only", "--diff-filter=ACMR").splitlines() if p]

    for path in staged:
        name = path.rsplit("/", 1)[-1]
        if ".sync-conflict-" in name or (name == "tokens.yaml" and not path.startswith(FAKE_DATA_PREFIX)):
            errors.append(f"{path}: vault or Syncthing conflict file must never be committed")

    try:
        vault = Vault(config.resolve(require_existing=False).vault_file)
    except (config.ConfigError, VeilkeepError) as exc:
        return not errors, errors + [f"warning: leak check skipped ({exc})"]
    if not vault.values:
        warnings.append("warning: leak check skipped (vault not configured or empty)")

    for path in staged:
        try:
            leaked = vault.leaks(_git("show", f":{path}"))
        except (subprocess.CalledProcessError, UnicodeDecodeError):
            continue  # binary or unreadable
        if leaked:
            errors.append(f"{path}: contains real values for {', '.join(leaked)}")

    return not errors, errors + warnings


def main() -> None:
    ok, messages = check_staged()
    for message in messages:
        print(f"veilkeep guard: {message}", file=sys.stderr)
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
