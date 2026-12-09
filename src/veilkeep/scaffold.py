"""`veilkeep init`: create the data and vault folders. Idempotent: never overwrites."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

from veilkeep import store
from veilkeep.config import Paths

TEMPLATES = resources.files("veilkeep") / "templates"
NO_INDEX = ".metadata_never_index"  # keeps macOS Spotlight out


def topic_templates() -> list[str]:
    return sorted(e.name[:-3] for e in (TEMPLATES / "topics").iterdir() if e.name.endswith(".md"))


def _write_new(path: Path, text: str, created: list[str], mode: int | None = None) -> None:
    if path.exists():
        return
    store.atomic_write(path, text, mode=mode)
    created.append(str(path))


def init(paths: Paths, topics: list[str] | None = None) -> list[str]:
    """Create folders, core.md and the given topic templates (all templates by default)."""
    created: list[str] = []
    data = paths.data_dir
    wanted = topic_templates() if topics is None else topics
    unknown = sorted(set(wanted) - set(topic_templates()))
    if unknown:
        raise store.VeilkeepError(f"no template for {', '.join(unknown)}; available: {', '.join(topic_templates())}")

    store.ensure_data_dirs(data)  # owner-only (0o700), tightened if it already exists
    _write_new(data / "core.md", (TEMPLATES / "core.md").read_text(encoding="utf-8"), created, store.FILE_MODE)
    _write_new(data / ".stignore", (TEMPLATES / "stignore").read_text(encoding="utf-8"), created)
    _write_new(data / NO_INDEX, "", created)
    # Don't add templates next to migrated data that already has topics, unless asked to.
    if topics is not None or not any((data / "topics").glob("*.md")):
        for name in wanted:
            _write_new(store.topic_path(data, name), (TEMPLATES / "topics" / f"{name}.md").read_text(encoding="utf-8"), created,
                       store.FILE_MODE)

    if paths.vault_dir:
        store.ensure_private_dir(paths.vault_dir)
        assert paths.vault_file is not None  # vault_dir is set
        _write_new(paths.vault_file, "# veilkeep vault: TOKEN -> real value. Plaintext; never commit.\n{}\n", created, 0o600)
        _write_new(paths.vault_dir / ".stignore", (TEMPLATES / "stignore").read_text(encoding="utf-8"), created)
        _write_new(paths.vault_dir / NO_INDEX, "", created)

    store.ensure_private_dir(paths.state_dir)
    return created
