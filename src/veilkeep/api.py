"""The four operations agents use. The MCP server and tests call these directly.

`work=True` is the mode for work tools (`veilkeep-mcp --work`): private topics are
invisible and can't be written to.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from datetime import datetime

from veilkeep import detect, store
from veilkeep.config import Paths
from veilkeep.store import CORE, Topic, VeilkeepError
from veilkeep.vault import Vault, _fold, token_name, tokens_in

CLIPBOARD_COMMANDS = (["pbcopy"], ["wl-copy"], ["xclip", "-selection", "clipboard"], ["clip"])
CLIPBOARD_PASTE = {
    "pbcopy": ["pbpaste"],
    "wl-copy": ["wl-paste", "--no-newline"],
    "xclip": ["xclip", "-selection", "clipboard", "-o"],
    "clip": ["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
}
ENV_CLIPBOARD_CLEAR = "VEILKEEP_CLIPBOARD_CLEAR_SECONDS"
DEFAULT_CLIPBOARD_CLEAR = 60


def _visible(topic: Topic, work: bool) -> bool:
    return not (work and topic.private)


def read(paths: Paths, topic: str = "", *, work: bool = False) -> str:
    """No topic: the overview (core + topic list). With a topic: its full text."""
    if topic:
        name = store.topic_name(topic)
        if name not in store.topic_names(paths.data_dir):
            return f"There is no topic {name!r}. Call read_persona() without a topic to see the list."
        found = store.load(paths.data_dir, name)
        if not _visible(found, work):
            # Same answer as a topic that doesn't exist, so a work app can't probe for private topics.
            return f"There is no topic {name!r}. Call read_persona() without a topic to see the list."
        return found.body.strip()

    topics = store.load_all(paths.data_dir, public_only=work)
    core = next((t for t in topics if t.name == CORE), None)
    lines = [core.body.strip() if core else "# Core\n\n(empty)", "", "## Topics (read_persona(topic=...))", ""]
    for t in topics:
        if t.name == CORE or not _visible(t, work):
            continue
        detail = f": {t.description}" if t.description else ""
        lines.append(f"- {t.name} ({len(t.facts())} facts){detail}")
    review = sum(len(t.section_facts(store.TO_REVIEW)) for t in topics if _visible(t, work))
    if review:
        lines += ["", f"{review} fact(s) are waiting in 'To review' sections."]
    return "\n".join(lines)


MAX_FACT = 2000
MAX_NEW_NAMES = 20
MAX_NAME_VALUE = 200


def _limit(label: str, text: str, maximum: int = MAX_FACT) -> None:
    if len(text) > maximum:
        raise VeilkeepError(f"{label} is too long ({len(text)} characters, the limit is {maximum}); shorten it or split it into several facts")


def _vault_for(paths: Paths, work: bool) -> Vault:
    """The vault a caller may use: work apps see only `work: true` entries."""
    return Vault(paths.vault_file, work_only=work)


def _store_names(vault: Vault, new_names: dict[str, str] | None, *, work: bool = False) -> list[str]:
    if new_names:
        if len(new_names) > MAX_NEW_NAMES:
            raise VeilkeepError(f"too many new_names ({len(new_names)}, the limit is {MAX_NEW_NAMES}); send fewer at a time")
        for raw, value in new_names.items():
            _limit(f"the value for {raw!r}", str(value), MAX_NAME_VALUE)
    if work and new_names:
        # Any collision with a hidden token would reveal it, so work apps never add names.
        raise VeilkeepError("work apps can't add new names; add them from a personal-mode app")
    added = []
    for raw, value in (new_names or {}).items():
        token = token_name(raw)
        if vault.add(token, value):
            added.append(token)
    return added


def _check_tokens(vault: Vault, text: str) -> None:
    unknown = tokens_in(text) - set(vault.values)
    if unknown and vault.configured:
        names = ", ".join("{{" + t + "}}" for t in sorted(unknown))
        raise VeilkeepError(f"unknown names {names}: pass them in new_names with their real value")


class Unconfirmed(VeilkeepError):
    """The text still holds things that look personal. Nothing was saved; the caller decides."""

    def __init__(self, candidates: list[detect.Candidate]):
        self.candidates = candidates
        listed = "; ".join(f"{c.kind} {c.value!r}" for c in candidates)
        super().__init__(
            f"this looks like it contains real details that have no token: {listed}. Nothing was saved. "
            "For each one that is personal, write a role-based {{TOKEN}} in the text and pass "
            "new_names={'TOKEN': '<real value>'}. For each that is not personal (a public place, a "
            "brand, a product), repeat the call with keep=['<value>'] to save it as written."
        )


def _confirm(text: str, keep: list[str] | None) -> None:
    """Refuse text with unflagged candidates unless the caller listed them in `keep`."""
    kept = {_fold(" ".join(k.split()))[0] for k in keep or []}
    pending = [c for c in detect.find(text) if _fold(" ".join(c.value.split()))[0] not in kept]
    if pending:
        raise Unconfirmed(pending)


def remember(
    paths: Paths,
    topic: str,
    fact: str,
    section: str = "",
    new_names: dict[str, str] | None = None,
    keep: list[str] | None = None,
    *,
    work: bool = False,
) -> dict:
    """Save a fact. Known real names become tokens automatically; new ones go to the vault."""
    with store.write_lock(paths.state_dir):
        if not fact.strip():
            raise VeilkeepError("empty fact")
        _limit("the fact", fact)
        section = store.clean_section(section) if section.strip() else ""
        name = store.topic_name(topic or CORE)
        exists = name in store.topic_names(paths.data_dir)
        target = store.load(paths.data_dir, name) if exists else store.new_topic(paths.data_dir, name, private=not work)
        if not _visible(target, work):
            raise VeilkeepError(f"topic {name!r} is private and can't be changed from this app")

        vault = _vault_for(paths, work)
        added = _store_names(vault, new_names, work=work)
        text, _ = vault.tokenize(" ".join(fact.split()))
        _check_tokens(vault, text)
        _confirm(text, keep)

        target.body = store.add_fact(target.body, section.strip() or store.DEFAULT_SECTION, text)
        if added:
            vault.save()
        store.save(target)
        return {"topic": name, "section": section.strip() or store.DEFAULT_SECTION, "saved": text,
                "new_names": added, "new_topic": not exists}


def correct(
    paths: Paths,
    topic: str,
    old: str,
    new: str = "",
    new_names: dict[str, str] | None = None,
    keep: list[str] | None = None,
    *,
    work: bool = False,
) -> dict:
    """Replace a saved fact, or remove it when `new` is empty."""
    with store.write_lock(paths.state_dir):
        _limit("old", old)
        _limit("new", new)
        name = store.topic_name(topic or CORE)
        target = store.load(paths.data_dir, name)
        if not _visible(target, work):
            raise VeilkeepError(f"unknown topic {name!r}")  # same as a topic that does not exist

        vault = _vault_for(paths, work)
        added = _store_names(vault, new_names, work=work)
        old_text, _ = vault.tokenize(" ".join(old.split()))
        new_text, _ = vault.tokenize(" ".join(new.split()))
        _check_tokens(vault, new_text)
        _confirm(new_text, keep)

        target.body = store.replace_fact(target.body, old_text, new_text)
        if added:
            vault.save()
        store.save(target)
        return {"topic": name, "old": old_text, "new": new_text or None, "new_names": added}


def _clear_delay() -> int:
    raw = os.environ.get(ENV_CLIPBOARD_CLEAR, "")
    try:
        return max(0, int(raw)) if raw else DEFAULT_CLIPBOARD_CLEAR
    except ValueError:
        return DEFAULT_CLIPBOARD_CLEAR


def _clipboard(text: str) -> str:
    for command in CLIPBOARD_COMMANDS:
        if shutil.which(command[0]):
            subprocess.run(command, input=text.encode(), check=True)
            delay = _clear_delay()
            paste = CLIPBOARD_PASTE.get(command[0])
            if delay and paste and shutil.which(paste[0]):
                digest = hashlib.sha256(text.encode()).hexdigest()
                subprocess.Popen(
                    [sys.executable, "-m", "veilkeep.clipclear", str(delay), json.dumps(command), json.dumps(paste), digest],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    start_new_session=os.name != "nt",
                )
                return f"your clipboard (cleared after {delay} seconds)"
            return "your clipboard"
    raise VeilkeepError(f"no clipboard tool found on {platform.system()}; use to='file'")


def write_for_real(paths: Paths, text: str, to: str = "clipboard", name: str = "", *, work: bool = False) -> dict:
    """Fill tokens with real values locally. Returns where the result went, never the text."""
    vault = Vault(paths.vault_file, work_only=work)
    if not vault.configured:
        raise VeilkeepError("no vault_dir configured, so names can't be filled in")
    if work:
        # Same answer whether a token is private or doesn't exist, so it can't be probed.
        blocked = sorted(t for t in tokens_in(text) if not vault.work_allowed(t))
        if blocked:
            raise VeilkeepError(
                "work apps can only fill placeholders marked `work: true` in the vault; not available: "
                + ", ".join(blocked)
            )
    filled, used, unknown = vault.fill(text)
    if to == "clipboard":
        location = _clipboard(filled)
    elif to == "file":
        stem = re.sub(r"[^A-Za-z0-9._-]", "-", name)[:80].strip(".-") or datetime.now().strftime("%Y%m%d-%H%M%S")
        store.ensure_private_dir(paths.state_dir)
        store.ensure_private_dir(paths.state_dir / "outbox")
        path = paths.state_dir / "outbox" / (stem if "." in stem else f"{stem}.txt")
        store.atomic_write(path, filled, mode=0o600)
        location = str(path)
    else:
        raise VeilkeepError("to must be 'clipboard' or 'file'")
    return {"written_to": location, "filled": used, "unknown": unknown, "chars": len(filled)}
