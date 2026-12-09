"""Find things in a fact that look like names, emails, phone numbers or IBANs but are not tokens.

This only proposes. Nothing is ever replaced from here: `api.remember` and `api.correct` refuse a
fact that still contains candidates until the caller either gives them a token (`new_names`) or
says they are fine as written (`keep`). It is a heuristic and says so: see docs/how-it-works.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from veilkeep.vault import alphabets, strip_ignorable

EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+(?![\w-])")
PHONE = re.compile(r"(?<![\w+])\+?\d(?:[\d ().-]{6,18})\d(?!\w)")
IBAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?(?![A-Za-z0-9])")
DATE = re.compile(r"^\d{4}[-./]\d{1,2}[-./]\d{1,2}$|^\d{1,2}[-./]\d{1,2}[-./]\d{2,4}$")
WORD = re.compile(r"[^\W\d_][\w'’-]*")
TOKEN = re.compile(r"\{\{[A-Z][A-Z0-9_]*\}\}")

# Capitalised words that are not names. Deliberately short: a long list would hide real names.
COMMON = {
    "i", "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday",
    "saturday", "sunday", "mr", "mrs", "ms", "dr",
    "ιανουάριος", "φεβρουάριος", "μάρτιος", "απρίλιος", "μάιος", "ιούνιος", "ιούλιος",
    "αύγουστος", "σεπτέμβριος", "οκτώβριος", "νοέμβριος", "δεκέμβριος",
    "δευτέρα", "τρίτη", "τετάρτη", "πέμπτη", "παρασκευή", "σάββατο", "κυριακή",
}


@dataclass(frozen=True)
class Candidate:
    kind: str  # name | email | phone | iban
    value: str


def _iban_ok(raw: str) -> bool:
    iban = raw.replace(" ", "")
    if not 15 <= len(iban) <= 34:
        return False
    moved = iban[4:] + iban[:4]
    digits = "".join(str(int(c, 36)) for c in moved)
    return int(digits) % 97 == 1


def _phone_ok(raw: str) -> bool:
    digits = re.sub(r"\D", "", raw)
    if not 8 <= len(digits) <= 15 or DATE.match(raw.strip()):
        return False
    if raw.lstrip().startswith("+"):
        return True
    if digits == raw.strip():  # a bare run of digits: only a 10-digit one reads as a phone number
        return len(digits) == 10
    return len(digits) >= 9


def _is_cap(word: str) -> bool:
    folded = word.casefold()
    if folded in COMMON or folded.rstrip("s") in COMMON:  # "Mondays", "Marches"
        return False
    return len(word) > 1 and word[0].isupper() and not word.isupper()


def _names(text: str) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    words = list(WORD.finditer(text))
    i = 0
    while i < len(words):
        m = words[i]
        if not _is_cap(m.group()):
            i += 1
            continue
        j = i
        while (
            j + 1 < len(words)
            and text[words[j].end():words[j + 1].start()] == " "
            and _is_cap(words[j + 1].group())
        ):
            j += 1
        before = text[:m.start()].rstrip()
        sentence_start = not before or before[-1] in ".!?:;\n"
        first = i
        if sentence_start and j - i >= 2:
            first = i + 1  # "Meets Robin Example": the first word is just a capital letter
        # A word mixing alphabets ("Rоbin" with a Cyrillic о) is never an ordinary capitalised word.
        if j > i or not sentence_start or len(alphabets(m.group())) > 1:
            found.append((words[first].start(), text[words[first].start():words[j].end()]))
        i = j + 1
    return found


def find(text: str) -> list[Candidate]:
    """Candidates in `text`, in order of appearance, without repeats. Existing {{TOKENS}} are ignored."""
    # Invisible characters (zero-width space, soft hyphen, ...) would split "Jo​hn" into pieces
    # that no longer look like a name; values are reported without them.
    clean = TOKEN.sub(lambda m: " " * len(m.group()), strip_ignorable(text))
    hits: list[tuple[int, Candidate]] = []
    taken: list[tuple[int, int]] = []

    def add(m: re.Match, kind: str) -> None:
        taken.append((m.start(), m.end()))
        hits.append((m.start(), Candidate(kind, m.group().strip())))

    for m in EMAIL.finditer(clean):
        add(m, "email")
    for m in IBAN.finditer(clean):
        if _iban_ok(m.group()):
            add(m, "iban")
    for m in PHONE.finditer(clean):
        if _phone_ok(m.group()) and not any(m.start() < b and a < m.end() for a, b in taken):
            add(m, "phone")
    for pos, value in _names(clean):
        if not any(a <= pos < b for a, b in taken):
            hits.append((pos, Candidate("name", value)))
    seen, out = set(), []
    for _, cand in sorted(hits, key=lambda h: h[0]):
        if cand not in seen:
            seen.add(cand)
            out.append(cand)
    return out
