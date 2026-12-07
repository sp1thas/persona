"""The four operations agents use. The MCP server and tests call these directly.

`work=True` is the mode for work tools (`veilkeep-mcp --work`): private topics are
invisible and can't be written to.
"""

from __future__ import annotations

import platform
import re
import shutil
import subprocess
from datetime import datetime

from veilkeep import store
from veilkeep.config import Paths
from veilkeep.store import CORE, Topic, VeilkeepError
from veilkeep.vault import Vault, token_name, tokens_in

CLIPBOARD_COMMANDS = (["pbcopy"], ["wl-copy"], ["xclip", "-selection", "clipboard"], ["clip"])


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
            return f"Topic {name!r} is private and not available in this app."
        return found.body.strip()

    topics = store.load_all(paths.data_dir)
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


def _store_names(vault: Vault, new_names: dict[str, str] | None) -> list[str]:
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


def remember(
    paths: Paths,
    topic: str,
    fact: str,
    section: str = "",
    new_names: dict[str, str] | None = None,
    *,
    work: bool = False,
) -> dict:
    """Save a fact. Known real names become tokens automatically; new ones go to the vault."""
    with store.write_lock(paths.state_dir):
        if not fact.strip():
            raise VeilkeepError("empty fact")
        name = store.topic_name(topic or CORE)
        exists = name in store.topic_names(paths.data_dir)
        target = store.load(paths.data_dir, name) if exists else store.new_topic(paths.data_dir, name, private=not work)
        if not _visible(target, work):
            raise VeilkeepError(f"topic {name!r} is private and can't be changed from this app")

        vault = Vault(paths.vault_file)
        added = _store_names(vault, new_names)
        text, _ = vault.tokenize(" ".join(fact.split()))
        _check_tokens(vault, text)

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
    *,
    work: bool = False,
) -> dict:
    """Replace a saved fact, or remove it when `new` is empty."""
    with store.write_lock(paths.state_dir):
        name = store.topic_name(topic or CORE)
        target = store.load(paths.data_dir, name)
        if not _visible(target, work):
            raise VeilkeepError(f"topic {name!r} is private and can't be changed from this app")

        vault = Vault(paths.vault_file)
        added = _store_names(vault, new_names)
        old_text, _ = vault.tokenize(" ".join(old.split()))
        new_text, _ = vault.tokenize(" ".join(new.split()))
        _check_tokens(vault, new_text)

        target.body = store.replace_fact(target.body, old_text, new_text)
        if added:
            vault.save()
        store.save(target)
        return {"topic": name, "old": old_text, "new": new_text or None, "new_names": added}


def _clipboard(text: str) -> str:
    for command in CLIPBOARD_COMMANDS:
        if shutil.which(command[0]):
            subprocess.run(command, input=text.encode(), check=True)
            return "your clipboard"
    raise VeilkeepError(f"no clipboard tool found on {platform.system()}; use to='file'")


def write_for_real(paths: Paths, text: str, to: str = "clipboard", name: str = "") -> dict:
    """Fill tokens with real values locally. Returns where the result went, never the text."""
    vault = Vault(paths.vault_file)
    if not vault.configured:
        raise VeilkeepError("no vault_dir configured, so names can't be filled in")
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
    return {"written_to": location, "filled": used, "unknown": unknown}
