"""The access log, `<state_dir>/access.jsonl`: rotation and the `veilkeep log` viewer.

Every MCP tool call appends one JSON line (see server.py). When the file reaches
`log_max_bytes` (config.toml, default 1 MB; 0 turns rotation off) it is renamed to
`access.jsonl.1`, older copies shift to `.2`, `.3`, … and anything past `log_keep` (default 5)
is deleted. Rotation runs under its own lock, so several apps writing at once rotate once. If a
rename fails (on Windows a file another process holds open can't be renamed) the line is simply
appended and rotation is retried on the next call.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from datetime import date, datetime, time
from pathlib import Path

from filelock import FileLock, Timeout

from veilkeep import config, store
from veilkeep.config import Paths
from veilkeep.store import VeilkeepError

LOG_FILE = "access.jsonl"
DEFAULT_MAX_BYTES = 1_000_000
DEFAULT_KEEP = 5
MAX_KEEP = 100


def _int_setting(paths: Paths, key: str, default: int) -> int:
    value = config.setting(paths, key, default)
    if isinstance(value, bool):
        return default
    try:
        return max(0, int(str(value)))
    except ValueError:
        return default


def limits(paths: Paths) -> tuple[int, int]:
    """(max bytes before rotating, rotated files kept), from config.toml."""
    keep = min(_int_setting(paths, "log_keep", DEFAULT_KEEP), MAX_KEEP)
    return _int_setting(paths, "log_max_bytes", DEFAULT_MAX_BYTES), keep


def _rotated(state_dir: Path, n: int) -> Path:
    return state_dir / f"{LOG_FILE}.{n}"


def rotate(paths: Paths) -> bool:
    """Rotate when the log has reached its size limit. Returns True when it did."""
    max_bytes, keep = limits(paths)
    current = paths.state_dir / LOG_FILE
    if not max_bytes or not current.exists() or current.stat().st_size < max_bytes:
        return False
    try:
        with FileLock(paths.state_dir / "log.lock", timeout=5):
            if not current.exists() or current.stat().st_size < max_bytes:
                return False  # another process rotated it meanwhile
            if keep:
                _rotated(paths.state_dir, keep).unlink(missing_ok=True)
            for n in range(keep - 1, 0, -1):
                if _rotated(paths.state_dir, n).exists():
                    os.replace(_rotated(paths.state_dir, n), _rotated(paths.state_dir, n + 1))
            if keep:
                os.replace(current, _rotated(paths.state_dir, 1))
            else:
                current.unlink()
            for stale in paths.state_dir.glob(f"{LOG_FILE}.*"):
                suffix = stale.name.rsplit(".", 1)[-1]
                if suffix.isdigit() and int(suffix) > keep:
                    stale.unlink(missing_ok=True)  # left over from a larger log_keep
            return True
    except (OSError, Timeout):
        return False  # e.g. Windows: the file is open elsewhere; try again on the next call


def append(paths: Paths, record: dict) -> None:
    store.ensure_private_dir(paths.state_dir)
    rotate(paths)
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0)
    fd = os.open(paths.state_dir / LOG_FILE, flags, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


# --- the viewer --------------------------------------------------------------------------


def files(paths: Paths) -> list[Path]:
    """The log files, oldest first: access.jsonl.N … access.jsonl.1, access.jsonl."""
    rotated = []
    for path in paths.state_dir.glob(f"{LOG_FILE}.*"):
        suffix = path.name.rsplit(".", 1)[-1]
        if suffix.isdigit():
            rotated.append((int(suffix), path))
    found = [path for _, path in sorted(rotated, reverse=True)]
    current = paths.state_dir / LOG_FILE
    return found + ([current] if current.exists() else [])


def parse_when(raw: str, *, end: bool = False) -> datetime:
    """`2026-11-09` (the whole day: start for --since, end for --until) or `2026-11-09T10:21`."""
    text = raw.strip()
    try:
        if len(text) == 10:
            day = date.fromisoformat(text)
            return datetime.combine(day, time.max if end else time.min)
        return datetime.fromisoformat(text).replace(tzinfo=None)
    except ValueError:
        raise VeilkeepError(f"not a date: {raw!r} (use YYYY-MM-DD or YYYY-MM-DDTHH:MM)") from None


def records(paths: Paths) -> Iterable[dict]:
    for path in files(paths):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict):
                yield record


def query(
    paths: Paths,
    tools: list[str] | None = None,
    since: str = "",
    until: str = "",
    mode: str = "",
    limit: int = 50,
) -> list[dict]:
    """Matching records, oldest first; with a limit, the most recent `limit` of them."""
    start = parse_when(since) if since else None
    stop = parse_when(until, end=True) if until else None
    wanted = {t.strip() for t in tools or [] for t in t.split(",") if t.strip()}
    found = []
    for record in records(paths):
        if wanted and record.get("tool") not in wanted:
            continue
        if mode and record.get("mode") != mode:
            continue
        if start or stop:
            try:
                ts = datetime.fromisoformat(str(record.get("ts"))).replace(tzinfo=None)
            except ValueError:
                continue
            if (start and ts < start) or (stop and ts > stop):
                continue
        found.append(record)
    return found[-limit:] if limit else found


def format_record(record: dict) -> str:
    rest = {k: v for k, v in record.items() if k not in {"ts", "mode", "tool"} and v not in (None, [], "")}
    detail = " ".join(f"{k}={json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v}" for k, v in rest.items())
    return f"{record.get('ts', '?'):<19}  {record.get('mode', '?'):<8}  {record.get('tool', '?'):<14}  {detail}".rstrip()
