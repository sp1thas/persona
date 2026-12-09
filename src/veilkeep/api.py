"""The five operations agents use (read, search, remember, correct, write_for_real).

The MCP server and tests call these directly.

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

from veilkeep import config, detect, store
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


# Size caps, so one huge topic can't flood an app's context. Text past a cap is cut at a line
# boundary and a note tells the app to use search() for the rest.
MAX_READ_CHARS = 12_000   # one topic, or the core part of the overview
MAX_SUMMARY_CHARS = 200   # one topic's summary line in the overview


def _cap(text: str, limit: int, name: str) -> str:
    if len(text) <= limit:
        return text
    lines, used = [], 0
    for line in text.split("\n"):
        if used + len(line) + 1 > limit:
            break
        lines.append(line)
        used += len(line) + 1
    shown = "\n".join(lines).rstrip()
    total = sum(1 for line in text.split("\n") if line.startswith("- "))
    kept = sum(1 for line in lines if line.startswith("- "))
    return (
        f"{shown}\n\n[Truncated: {name!r} is {len(text)} characters with {total} facts; showing the first "
        f"{kept}. Use search(query=..., topic={name!r}) to find specific facts.]"
    )


def _summary(topic: Topic) -> str:
    """One line for the overview: the front-matter description, or the section names when there is none."""
    if topic.description:
        text = " ".join(topic.description.split())
    else:
        sections = [line[3:].strip() for line in topic.body.split("\n") if line.startswith("## ")]
        text = ("sections: " + ", ".join(sections)) if sections else ""
    return text if len(text) <= MAX_SUMMARY_CHARS else text[: MAX_SUMMARY_CHARS - 1].rstrip() + "…"


def read(paths: Paths, topic: str = "", *, work: bool = False) -> str:
    """No topic: the overview (core + topic list). With a topic: its text, capped at MAX_READ_CHARS."""
    if topic:
        name = store.topic_name(topic)
        if name not in store.topic_names(paths.data_dir):
            return f"There is no topic {name!r}. Call read_persona() without a topic to see the list."
        found = store.load_visible(paths.data_dir, name, work=work)
        if found is None:
            # Same answer as a topic that doesn't exist, so a work app can't probe for private topics.
            return f"There is no topic {name!r}. Call read_persona() without a topic to see the list."
        return _cap(found.body.strip(), MAX_READ_CHARS, name)

    topics = store.load_all(paths.data_dir, public_only=work)
    core = next((t for t in topics if t.name == CORE), None)
    core_text = _cap(core.body.strip(), MAX_READ_CHARS, CORE) if core else "# Core\n\n(empty)"
    lines = [core_text, "", "## Topics (read_persona(topic=...), or search(query=...) for specific facts)", ""]
    for t in topics:
        if t.name == CORE or not _visible(t, work):
            continue
        summary = _summary(t)
        detail = f": {summary}" if summary else ""
        lines.append(f"- {t.name} ({len(t.facts())} facts){detail}")
    review = sum(len(t.section_facts(store.TO_REVIEW)) for t in topics if _visible(t, work))
    if review:
        lines += ["", f"{review} fact(s) are waiting in 'To review' sections for the user to accept (`veilkeep review`)."]
    return "\n".join(lines)


MAX_QUERY = 500
MAX_TERMS = 20
DEFAULT_SEARCH_LIMIT = 10
MAX_SEARCH_LIMIT = 50
MAX_SNIPPET = 300         # characters of one fact shown in a result
MAX_SEARCH_CHARS = 6_000  # all snippets of one page together
WORD = re.compile(r"\w+")


def _terms(text: str) -> list[str]:
    seen: list[str] = []
    for term in WORD.findall(_fold(text)[0]):
        if term not in seen:
            seen.append(term)
    return seen


def _score(terms: list[str], fact: str, context: str) -> int:
    """Whole-word matches count 3, word-prefix matches 1, a match in the topic or section name 1.
    Facts matching every term get a bonus, so the most complete matches come first."""
    words = WORD.findall(_fold(fact)[0])
    around = set(WORD.findall(_fold(context)[0]))
    score = matched = 0
    for term in terms:
        if term in words:
            score, matched = score + 3, matched + 1
        elif any(w.startswith(term) for w in words):
            score, matched = score + 1, matched + 1
        if term in around:
            score += 1
    if not matched:
        return 0
    return score + (2 * len(terms) if matched == len(terms) and len(terms) > 1 else 0)


def _snippet(fact: str, terms: list[str]) -> str:
    if len(fact) <= MAX_SNIPPET:
        return fact
    folded, origin = _fold(fact)
    first = min((m.start() for t in terms if (m := re.search(rf"\b{re.escape(t)}", folded))), default=0)
    start = max(0, origin[first] - MAX_SNIPPET // 3) if first < len(origin) else 0
    end = min(len(fact), start + MAX_SNIPPET)
    start = max(0, end - MAX_SNIPPET)
    return ("…" if start else "") + fact[start:end].strip() + ("…" if end < len(fact) else "")


def search(
    paths: Paths,
    query: str,
    topic: str = "",
    limit: int = DEFAULT_SEARCH_LIMIT,
    offset: int = 0,
    *,
    work: bool = False,
) -> dict:
    """Ranked facts matching the query's words (accent- and case-insensitive; no embeddings).

    Known real names in the query are matched through their tokens, using the vault the caller may
    use (work apps: `work: true` entries only). Private topics are never searched in work mode, and
    an unknown or private `topic` gets the same answer. Results are paged (`limit`, `offset`) and
    the snippets of one page never exceed MAX_SEARCH_CHARS together.
    """
    _limit("the query", query, MAX_QUERY)
    if not isinstance(limit, int) or not isinstance(offset, int) or limit < 1 or offset < 0:
        raise VeilkeepError("limit must be at least 1 and offset at least 0")
    limit = min(limit, MAX_SEARCH_LIMIT)
    tokenized, _ = _vault_for(paths, work).tokenize(" ".join(query.split()))
    terms = _terms(tokenized)[:MAX_TERMS]
    if not terms:
        raise VeilkeepError("empty query: pass one or more words to look for")

    if topic:
        name = store.topic_name(topic)
        found = store.load_visible(paths.data_dir, name, work=work) if name in store.topic_names(paths.data_dir) else None
        if found is None:
            raise VeilkeepError(f"there is no topic {name!r}; call read_persona() to see the list")
        topics = [found]
    else:
        topics = [t for t in store.load_all(paths.data_dir, public_only=work) if _visible(t, work)]

    hits = []
    for order, t in enumerate(topics):
        section = ""
        for line_no, line in enumerate(t.body.split("\n")):
            if line.startswith("## "):
                section = line[3:].strip()
            elif line.startswith("- ") and (fact := line[2:].strip()):
                score = _score(terms, fact, f"{t.name} {section}")
                if score:
                    hits.append((-score, order, line_no, t.name, section, fact))
    hits.sort()

    results: list[dict] = []
    used = 0
    for _neg, _order, _line, name, section, fact in hits[offset:offset + limit]:
        snippet = _snippet(fact, terms)
        if results and used + len(snippet) > MAX_SEARCH_CHARS:
            break
        used += len(snippet)
        results.append({"topic": name, "section": section, "fact": snippet, "score": -_neg})
    end = offset + len(results)
    return {"terms": len(terms), "total": len(hits), "offset": offset, "results": results,
            "next_offset": end if end < len(hits) else None}


REVIEW_SETTING = "review_saves"  # config.toml: queue saves from apps for review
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
    """Save a fact. Known real names become tokens automatically; new ones go to the vault.

    With `review_saves = true` in config.toml the fact waits in the topic's "To review" section
    (under "### <section>") until the user accepts it with `veilkeep review`.
    """
    with store.write_lock(paths.state_dir), store.recording(paths.state_dir, "remember"):
        if not fact.strip():
            raise VeilkeepError("empty fact")
        _limit("the fact", fact)
        section = store.clean_section(section) if section.strip() else ""
        name = store.topic_name(topic or CORE)
        exists = name in store.topic_names(paths.data_dir)
        target = store.load_visible(paths.data_dir, name, work=work) if exists else store.new_topic(paths.data_dir, name, private=not work)
        if target is None:
            raise VeilkeepError(f"topic {name!r} is private and can't be changed from this app")

        vault = _vault_for(paths, work)
        added = _store_names(vault, new_names, work=work)
        text, _ = vault.tokenize(" ".join(fact.split()))
        _check_tokens(vault, text)
        _confirm(text, keep)

        wanted = section.strip() or store.DEFAULT_SECTION
        pending = config.flag(paths, REVIEW_SETTING)
        if pending:
            target.body = store.add_review_fact(target.body, wanted, text)
        else:
            target.body = store.add_fact(target.body, wanted, text)
        if added:
            vault.save()
        store.save(target)
        return {"topic": name, "section": wanted, "saved": text,
                "new_names": added, "new_topic": not exists, "pending_review": pending}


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
    """Replace a saved fact, or remove (forget) it when `new` is empty."""
    with store.write_lock(paths.state_dir), store.recording(paths.state_dir, "correct"):
        _limit("old", old)
        _limit("new", new)
        name = store.topic_name(topic or CORE)
        target = store.load_visible(paths.data_dir, name, work=work)
        if target is None:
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
