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
import json
import os
import re
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import yaml
from filelock import FileLock, Timeout

FRONT_MATTER = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
CORE = "core"
TO_REVIEW = "To review"
DEFAULT_SECTION = "Notes"
TMP_SUFFIX = ".veilkeep-tmp"
# Topic files hold personal (if tokenised) text: owner-only, like the vault. Syncthing carries
# these bits to other devices, which is intended (see docs/setup.md).
FILE_MODE = 0o600
DIR_MODE = 0o700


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


def yaml_position(exc: yaml.YAMLError) -> str:
    """Where a YAML error is, without the text around it (PyYAML quotes the offending line,
    which may hold a real name; these messages can reach apps and the access log)."""
    mark = getattr(exc, "problem_mark", None)
    problem = getattr(exc, "problem", None) or "syntax error"
    return f"{problem} at line {mark.line + 1}, column {mark.column + 1}" if mark else problem


def parse(text: str) -> tuple[dict, str]:
    # Files edited on Windows may have CRLF line endings and a BOM; normalise before matching.
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    match = FRONT_MATTER.match(text)
    if not match:
        return {}, text
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise VeilkeepError(f"front-matter is not valid YAML ({yaml_position(exc)})") from None
    if not isinstance(meta, dict):
        raise VeilkeepError("front-matter must be a mapping")
    return meta, text[match.end():]


MAX_SECTION = 60


def clean_section(raw: str) -> str:
    """One plain line: no newlines, heading marks or markup, so a section name can't add headings."""
    text = re.sub(r"[#*`\[\]<>|~]", " ", raw)
    text = " ".join(text.split())[:MAX_SECTION].strip()
    return text or DEFAULT_SECTION


# File names: far below every file system's limit, and none of the device names Windows reserves
# (`con.md` would open the console there, not a file).
MAX_TOPIC_NAME = 100
WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def topic_name(raw: str) -> str:
    """Normalize what an agent passes ("Family", "side projects") to a file name."""
    name = re.sub(r"[^a-z0-9]+", "-", raw.strip().lower()).strip("-")
    if not name:
        raise VeilkeepError(f"invalid topic name {raw!r}")
    if len(name) > MAX_TOPIC_NAME:
        raise VeilkeepError(f"topic name too long ({len(name)} characters, the limit is {MAX_TOPIC_NAME})")
    if name in WINDOWS_RESERVED:
        raise VeilkeepError(f"{name!r} can't be a topic name (it is a reserved file name on Windows)")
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


def _read(data_dir: Path, name: str) -> tuple[Topic, object]:
    """A topic as parsed, plus its raw format marker (not yet checked)."""
    path = topic_path(data_dir, name)
    if not path.exists():
        raise VeilkeepError(f"unknown topic {name!r}")
    meta, body = parse(path.read_text(encoding="utf-8"))
    raw_format = meta.pop(FORMAT_KEY, None)
    return Topic(name=name, path=path, meta=meta, body=body), raw_format


def _checked(topic: Topic, raw_format: object) -> Topic:
    require_current(file_format(raw_format, str(topic.path)), str(topic.path))
    return topic


def load(data_dir: Path, name: str) -> Topic:
    return _checked(*_read(data_dir, name))


def load_visible(data_dir: Path, name: str, *, work: bool) -> Topic | None:
    """A topic, or None when it is private and the caller is a work app. Privacy is decided
    before the format is checked, so a work app never gets an error (which names the file)
    about a private topic."""
    topic, raw_format = _read(data_dir, name)
    if work and topic.private:
        return None
    return _checked(topic, raw_format)


def load_all(data_dir: Path, *, public_only: bool = False) -> list[Topic]:
    """All topics. With public_only (work apps) private topics are dropped as soon as their
    front-matter is read (before their format is checked), so their text is never held by the
    work-mode process and their problems never surface there."""
    topics = []
    for name in topic_names(data_dir):
        topic = load_visible(data_dir, name, work=public_only)
        if topic is not None:
            topics.append(topic)
    return topics


def new_topic(data_dir: Path, name: str, private: bool) -> Topic:
    title = name.replace("-", " ").capitalize()
    meta = {"private": True} if private else {}
    return Topic(name=name, path=topic_path(data_dir, name), meta=meta, body=f"# {title}\n")


def ensure_private_dir(path: Path) -> None:
    """Create a directory that only the owner can open (0o700), tightening it if it exists."""
    path.mkdir(parents=True, exist_ok=True, mode=DIR_MODE)
    os.chmod(path, DIR_MODE)  # mkdir's mode is masked by the umask and ignored for existing dirs


def ensure_data_dirs(data_dir: Path) -> None:
    """The data folder and its topics/ folder, owner-only (0o700)."""
    ensure_private_dir(data_dir)
    ensure_private_dir(data_dir / "topics")


def _write_topic(path: Path, text: str) -> None:
    if not path.parent.exists():  # a new data or topics folder: owner-only from the start
        for folder in reversed([path.parent, *path.parent.parents]):
            if not folder.exists():
                ensure_private_dir(folder)
    atomic_write(path, text, mode=FILE_MODE)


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
def write_lock(state_dir: Path, timeout: float = 30.0, busy: str = "") -> Iterator[None]:
    """Serialise read-modify-write cycles across processes (several AI apps can run at once).

    The lock file lives in the per-device state dir, which is never synced. `busy` replaces the
    error raised when the lock is still held after `timeout` seconds. The lock is not reentrant
    across `write_lock` calls: code that already holds it must not take it again.
    """
    ensure_private_dir(state_dir)
    lock = FileLock(state_dir / "write.lock", timeout=timeout)
    try:
        lock.acquire()
    except Timeout:
        raise VeilkeepError(busy or "another veilkeep write is in progress; try again in a moment") from None
    try:
        yield
    finally:
        lock.release()


# --- change log ---------------------------------------------------------------------
# Every save made while `recording(state_dir, source)` is active appends one line to
# <state_dir>/changes.jsonl: the topic, what made the change, and the whole file before and
# after (tokenised text, as stored). It is per device (the state dir is never synced), append
# only, and is what `veilkeep undo` restores from. See history.py.
CHANGES_FILE = "changes.jsonl"
_RECORDING: ContextVar[tuple[Path, str] | None] = ContextVar("veilkeep_recording", default=None)


@contextmanager
def recording(state_dir: Path, source: str) -> Iterator[None]:
    token = _RECORDING.set((state_dir, source))
    try:
        yield
    finally:
        _RECORDING.reset(token)


def _record(name: str, before: str | None, after: str | None, **extra) -> None:
    active = _RECORDING.get()
    if active is None or before == after:
        return
    state_dir, source = active
    from veilkeep.config import hostname  # config imports store, so import here

    ensure_private_dir(state_dir)
    entry = {
        "id": secrets.token_hex(6),
        "ts": datetime.now().isoformat(timespec="seconds"),
        "device": hostname(),
        "source": source,
        "topic": name,
        "before": before,
        "after": after,
        **extra,
    }
    fd = os.open(state_dir / CHANGES_FILE, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _current(path: Path) -> str | None:
    return path.read_text(encoding="utf-8") if path.exists() else None


def save(topic: Topic) -> None:
    text = topic.render()
    before = _current(topic.path) if _RECORDING.get() else None
    _write_topic(topic.path, text)
    _record(topic.name, before, text)


def restore(data_dir: Path, name: str, text: str | None, **extra) -> None:
    """Put a topic file back to an earlier exact text (None: the file did not exist). Recorded."""
    path = topic_path(data_dir, name)
    before = _current(path)
    if text is None:
        path.unlink(missing_ok=True)
    else:
        _write_topic(path, text)
    _record(name, before, text, **extra)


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


# --- the review queue ("## To review") ---------------------------------------------
# With `review_saves = true` in config.toml, facts saved by apps wait in the topic's
# "## To review" section, grouped under "### <target section>", until `veilkeep review`
# accepts (moves them to the target section) or rejects (deletes) them. Bullets typed there
# by hand, or moved there by `migrate`, have no target and go to DEFAULT_SECTION.


@dataclass
class ReviewItem:
    line: int     # index in body.split("\n")
    target: str   # the section it goes to when accepted ("" means DEFAULT_SECTION)
    text: str


def review_items(body: str) -> list[ReviewItem]:
    lines = body.split("\n")
    bounds = _section_range(lines, TO_REVIEW)
    if bounds is None:
        return []
    items, target = [], ""
    for i in range(bounds[0] + 1, bounds[1]):
        if lines[i].startswith("### "):
            target = lines[i][4:].strip()
        elif lines[i].startswith("- ") and lines[i][2:].strip():
            items.append(ReviewItem(i, target, lines[i][2:].strip()))
    return items


def _render_review(items: list[tuple[str, str]]) -> list[str]:
    if not items:
        return []
    out = ["## " + TO_REVIEW, ""]
    order: list[str] = []
    for target, _ in items:
        if target not in order:
            order.append(target)
    for target in sorted(order, key=lambda t: t != ""):  # untargeted bullets first, without a heading
        if target:
            out += [f"### {target}", ""]
        out += [f"- {text}" for t, text in items if t == target] + [""]
    return out


def _replace_review(body: str, items: list[tuple[str, str]]) -> str:
    lines = body.rstrip("\n").split("\n") if body.strip() else []
    bounds = _section_range(lines, TO_REVIEW)
    block = _render_review(items)
    if bounds is None:
        if not block:
            return body
        lines += [""] + block
    else:
        start, end = bounds
        while start > 0 and not lines[start - 1].strip():
            start -= 1
        tail = lines[end:]
        lines = lines[:start] + ([""] + block if block else []) + ([""] + tail if tail else [])
    text = "\n".join(lines).strip("\n")
    return re.sub(r"\n{3,}", "\n\n", text) + "\n"


def add_review_fact(body: str, target: str, text: str) -> str:
    """Queue a fact in "## To review" under "### <target>". Raises on duplicates."""
    bullet = f"- {text.strip()}"
    lines = body.split("\n")
    bounds = _section_range(lines, target)
    if bounds and any(lines[i].rstrip() == bullet for i in range(bounds[0] + 1, bounds[1])):
        raise VeilkeepError("already saved")
    items = [(item.target, item.text) for item in review_items(body)]
    if any(t == text.strip() for _, t in items):
        raise VeilkeepError("already waiting for review")
    return _replace_review(body, items + [(target, text.strip())])


def take_review_item(body: str, item: ReviewItem) -> str:
    """The body without one queued fact (the review section disappears when it empties)."""
    rest = [(i.target, i.text) for i in review_items(body) if i.line != item.line]
    return _replace_review(body, rest)
