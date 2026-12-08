"""`veilkeep export`: copy every topic, tokenised as stored, to a folder or a .zip archive.

The vault (the real values behind the placeholders) is left out unless `--with-vault` is
given, and the CLI warns when it is. The export is refused inside a git repository, inside
this code repo, and inside the data or vault folders. Files are created owner-only.
"""

from __future__ import annotations

import os
import zipfile
from pathlib import Path

from veilkeep import config, store
from veilkeep.config import Paths
from veilkeep.store import VeilkeepError


def _check_destination(paths: Paths, dest: Path) -> None:
    if dest.exists() and (dest.is_file() or any(dest.iterdir())):
        raise VeilkeepError(f"{dest} already exists; pick a new folder or archive name")
    parent = dest.parent
    if config.REPO_ROOT is not None and (dest == config.REPO_ROOT or config.REPO_ROOT in dest.parents):
        raise VeilkeepError(f"{dest} is inside the Veilkeep code repo; export somewhere else")
    repo = config.git_root(parent)
    if repo is not None:
        raise VeilkeepError(f"{dest} is inside a git repository ({repo}); personal data must not be")
    for label, folder in (("data", paths.data_dir), ("vault", paths.vault_dir)):
        if folder is not None and (dest == folder or folder in dest.parents):
            raise VeilkeepError(f"{dest} is inside the {label} folder; export somewhere else")


def _collect(paths: Paths, with_vault: bool) -> dict[str, str]:
    files: dict[str, str] = {}
    for name in store.topic_names(paths.data_dir):
        path = store.topic_path(paths.data_dir, name)
        files[path.relative_to(paths.data_dir).as_posix()] = path.read_text(encoding="utf-8")
    if with_vault:
        vault_file = paths.vault_file
        if vault_file is None or not vault_file.exists():
            raise VeilkeepError("--with-vault: no vault file is configured or it does not exist")
        files[f"vault/{vault_file.name}"] = vault_file.read_text(encoding="utf-8-sig")
    return files


def export(paths: Paths, destination: str | os.PathLike, *, with_vault: bool = False) -> dict:
    dest = Path(destination).expanduser().resolve()
    _check_destination(paths, dest)
    with store.write_lock(paths.state_dir):  # a consistent snapshot, not half of a concurrent save
        files = _collect(paths, with_vault)
    if dest.suffix.lower() == ".zip":
        dest.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(fd, "wb") as fh, zipfile.ZipFile(fh, "w", zipfile.ZIP_DEFLATED) as archive:
            for relative, text in files.items():
                archive.writestr(relative, text)
    else:
        store.ensure_private_dir(dest)
        for relative, text in files.items():
            target = dest / relative
            store.ensure_private_dir(target.parent)
            store.atomic_write(target, text, mode=0o600)
    topics = sum(1 for relative in files if not relative.startswith("vault/"))
    return {"destination": str(dest), "topics": topics, "vault": with_vault}
