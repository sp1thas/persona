"""Topic files: markdown, facts as bullets under `## Section`, optional front-matter.

    <data_dir>/core.md           the overview, always visible
    <data_dir>/topics/<name>.md  one file per topic

Front-matter is optional; three keys are used:

    format: 2                    data format version (added on every write; see docs/format.md)
    description: one line shown in the topic list
    private: true                hidden from work tools (`veilkeep-mcp --work`)
"""

from __future__ import annotations

import difflib
import os
import re
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from filelock import FileLock, Timeout

FRONT_MATTER = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
CORE = "core"
TO_REVIEW = "To review"
DEFAULT_SECTION = "Notes"
TMP_SUFFIX = ".veilkeep-tmp"


class VeilkeepError(Exception):
    pass


# --- data format version -----------------------------------------------------------
# One number for every data file (topic front-matter `format:`, vault `format:`). Format 1
# is the original layout (modules/, inbox/, policy.yaml), which never carried a marker; a
# file without a marker is format 2, so existing files keep loading. Steps from one version
# to the next live in `migrate.STEPS`.
FORMAT_KEY = "format"
FORMAT_VERSION = 2
BASELINE_FORMAT = 2  # what a file without a marker is


class FormatError(VeilkeepError):
    """A data file whose format this version of veilkeep can't use as-is."""


def file_format(raw: object, where: str) -> int:
    """The format version a file declares (`raw` is its marker value, None when absent).

    Refuses files newer than this version of veilkeep understands, with a readable message.
    """
    if raw is None:
        return BASELINE_FORMAT
    text = str(raw).strip()
    if isinstance(raw, bool) or not text.isdigit() or int(text) < 1:
        raise FormatError(f"{where}: `{FORMAT_KEY}: {raw}` is not a format version (expected a whole number like {FORMAT_VERSION})")
    version = int(text)
    if version > FORMAT_VERSION:
        raise FormatError(
            f"{where} uses data format {version}, but this version of veilkeep only understands formats up to "
            f"{FORMAT_VERSION}. It was probably written by a newer veilkeep on another device: upgrade veilkeep "
            f"here (for example `uv tool upgrade veilkeep`). The file was not changed."
        )
    return version


# Set by `migrate` while step N -> N+1 runs: writes carry marker N+1 and older files load,
# so a step can use load/save and Vault as usual. Newer files are still refused.
_MIGRATING_TO: ContextVar[int | None] = ContextVar("veilkeep_migrating_to", default=None)


@contextmanager
def migrating_to(version: int) -> Iterator[None]:
    token = _MIGRATING_TO.set(version)
    try:
        yield
    finally:
        _MIGRATING_TO.reset(token)


def writing_format() -> int:
    """The marker written on save: the current format, or a running migration step's target."""
    target = _MIGRATING_TO.get()
    return FORMAT_VERSION if target is None else target


def require_current(version: int, where: str) -> None:
    if version < FORMAT_VERSION and _MIGRATING_TO.get() is None:
        raise FormatError(f"{where} uses the older data format {version}: run `veilkeep migrate` (it backs up first).")


@dataclass
class Topic:
    name: str
    path: Path
    meta: dict = field(default_factory=dict)
    body: str = ""

    @property
    def private(self) -> bool:
        return self.name != CORE and bool(self.meta.get("private", False))

    @property
    def description(self) -> str:
        return str(self.meta.get("description", ""))

    def facts(self) -> list[str]:
        return [line[2:].strip() for line in self.body.splitlines() if line.startswith("- ")]

    def section_facts(self, section: str) -> list[str]:
        lines = self.body.split("\n")
        bounds = _section_range(lines, section)
        if bounds is None:
            return []
        return [lines[i][2:].strip() for i in range(bounds[0] + 1, bounds[1]) if lines[i].startswith("- ")]

    def render(self) -> str:
        meta_dict = {FORMAT_KEY: writing_format(), **{k: v for k, v in self.meta.items() if k != FORMAT_KEY}}
        meta = yaml.safe_dump(meta_dict, sort_keys=False, allow_unicode=True, default_flow_style=False, width=10_000)
        return f"---\n{meta}---\n{self.body}"


def parse(text: str) -> tuple[dict, str]:
    # Files edited on Windows may have CRLF line endings and a BOM; normalise before matching.
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    match = FRONT_MATTER.match(text)
    if not match:
        return {}, text
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise VeilkeepError(f"front-matter is not valid YAML ({exc})") from None
    if not isinstance(meta, dict):
        raise VeilkeepError("front-matter must be a mapping")
    return meta, text[match.end():]


MAX_SECTION = 60


def clean_section(raw: str) -> str:
    """One plain line: no newlines, heading marks or markup, so a section name can't add headings."""
    text = re.sub(r"[#*`\[\]<>|~]", " ", raw)
    text = " ".join(text.split())[:MAX_SECTION].strip()
    return text or DEFAULT_SECTION


def topic_name(raw: str) -> str:
    """Normalize what an agent passes ("Family", "side projects") to a file name."""
    name = re.sub(r"[^a-z0-9]+", "-", raw.strip().lower()).strip("-")
    if not name:
        raise VeilkeepError(f"invalid topic name {raw!r}")
    return name


def is_conflict(path: Path) -> bool:
    return ".sync-conflict-" in path.name


def topic_path(data_dir: Path, name: str) -> Path:
    return data_dir / "core.md" if name == CORE else data_dir / "topics" / f"{name}.md"


def topic_names(data_dir: Path) -> list[str]:
    names = [CORE] if (data_dir / "core.md").exists() else []
    for path in sorted((data_dir / "topics").glob("*.md")):
        if not path.name.startswith(".") and not is_conflict(path):
            names.append(path.stem)
    return names


def load(data_dir: Path, name: str) -> Topic:
    path = topic_path(data_dir, name)
    if not path.exists():
        raise VeilkeepError(f"unknown topic {name!r}")
    meta, body = parse(path.read_text(encoding="utf-8"))
    require_current(file_format(meta.pop(FORMAT_KEY, None), str(path)), str(path))
    return Topic(name=name, path=path, meta=meta, body=body)


def load_all(data_dir: Path, *, public_only: bool = False) -> list[Topic]:
    """All topics. With public_only (work apps) private topics are dropped as soon as their
    front-matter is read, so their text is never held by the work-mode process."""
    topics = []
    for name in topic_names(data_dir):
        topic = load(data_dir, name)
        if public_only and topic.private:
            continue
        topics.append(topic)
    return topics


def new_topic(data_dir: Path, name: str, private: bool) -> Topic:
    title = name.replace("-", " ").capitalize()
    meta = {"private": True} if private else {}
    return Topic(name=name, path=topic_path(data_dir, name), meta=meta, body=f"# {title}\n")


def ensure_private_dir(path: Path) -> None:
    """Create a directory that only the owner can open (0o700), tightening it if it exists."""
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path, 0o700)  # mkdir's mode is masked by the umask and ignored for existing dirs


def atomic_write(path: Path, text: str, mode: int | None = None) -> None:
    """Write via temp file + rename so Syncthing never sees a half-written file.

    The temp file is created with its final mode (no write-then-chmod window), so a
    private file is never readable by others, not even briefly.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    # Unique per call, so concurrent writers (or a crashed earlier one) never collide.
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}{TMP_SUFFIX}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    fd = os.open(tmp, flags, 0o666 if mode is None else mode)  # no mode: the umask decides, as before
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


@contextmanager
def write_lock(state_dir: Path, timeout: float = 30.0) -> Iterator[None]:
    """Serialise read-modify-write cycles across processes (several AI apps can run at once).

    The lock file lives in the per-device state dir, which is never synced.
    """
    ensure_private_dir(state_dir)
    try:
        with FileLock(state_dir / "write.lock", timeout=timeout):
            yield
    except Timeout:
        raise VeilkeepError("another veilkeep write is in progress; try again in a moment") from None


def save(topic: Topic) -> None:
    atomic_write(topic.path, topic.render())


# --- facts inside a topic body ---------------------------------------------------


def _section_range(lines: list[str], section: str) -> tuple[int, int] | None:
    start = None
    for i, line in enumerate(lines):
        if start is None:
            if line.strip().lower() == f"## {section}".lower():
                start = i
        elif line.startswith("## ") or line.startswith("# "):
            return start, i
    return (start, len(lines)) if start is not None else None


def add_fact(body: str, section: str, text: str) -> str:
    """Append a bullet to a section (created if missing). Raises on exact duplicates."""
    lines = body.rstrip("\n").split("\n") if body.strip() else []
    bullet = f"- {text.strip()}"
    bounds = _section_range(lines, section)
    if bounds is None:
        lines += ["", f"## {section}", "", bullet]
    else:
        start, end = bounds
        if any(lines[i].rstrip() == bullet for i in range(start + 1, end)):
            raise VeilkeepError("already saved")
        insert_at = end
        while insert_at - 1 > start and not lines[insert_at - 1].strip():
            insert_at -= 1
        if insert_at - 1 == start:  # empty section: keep a blank line after the heading
            lines.insert(insert_at, "")
            insert_at += 1
        lines.insert(insert_at, bullet)
        if insert_at + 1 < len(lines) and lines[insert_at + 1].strip():
            lines.insert(insert_at + 1, "")
    return "\n".join(lines).lstrip("\n") + "\n"


def replace_fact(body: str, old: str, new: str) -> str:
    """Replace (or, with an empty `new`, remove) the bullet matching `old` exactly, in any section."""
    lines = body.replace("\r\n", "\n").split("\n")
    target = f"- {' '.join(old.split())}"
    matches = [i for i, line in enumerate(lines) if " ".join(line.split()) == target]
    if not matches:
        bullets = [line[2:].strip() for line in lines if line.startswith("- ")]
        close = difflib.get_close_matches(" ".join(old.split()), bullets, n=1, cutoff=0.6)
        hint = f" Did you mean {close[0]!r}?" if close else " Read the topic and copy the line exactly."
        raise VeilkeepError(f"no saved fact matches {old!r}.{hint}")
    if len(matches) > 1:
        raise VeilkeepError(f"{old!r} appears more than once; remove the duplicate by hand")
    if new.strip():
        lines[matches[0]] = f"- {new.strip()}"
    else:
        del lines[matches[0]]
    return "\n".join(lines)
