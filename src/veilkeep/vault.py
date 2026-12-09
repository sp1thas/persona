"""The vault: `tokens.yaml` mapping TOKEN -> real value (plaintext by default).

    PARTNER: Robin Example
    BANK_MAIN: {value: Example Bank, note: day-to-day bank}   # long form also accepted
    OFFICE_CITY: {value: Springfield, work: true}             # work apps may fill this one
    format: 2                                                 # data format marker, added on save

Writes swap known real values for {{TOKENS}} automatically (`tokenize`). Values only
leave this module through `fill`, whose output goes to the clipboard or a file,
never back to a model.

Optionally the vault is encrypted on disk as `tokens.yaml.age` (see encryption.py): a vault
whose path ends in `.age` is decrypted on load and encrypted on save, transparently.
"""

from __future__ import annotations

import os
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import yaml

from veilkeep import encryption
from veilkeep._confusables import PROTOTYPES
from veilkeep.store import (
    BASELINE_FORMAT,
    FORMAT_KEY,
    VeilkeepError,
    atomic_write,
    file_format,
    require_current,
    writing_format,
    yaml_position,
)

TOKEN = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")
TOKEN_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")
# Values shorter than this collide with ordinary words too often to replace automatically.
MIN_VALUE_LEN = 3
# Between the words of a stored value: whitespace (line breaks included), or the joiners and
# markdown emphasis that glue words without changing them ("Robin-Example", "robin.example@…",
# "**Robin** Example").
WORD_GAP = r"[\s\-_.*~]+"
HEADER = "# veilkeep vault: TOKEN -> real value. Plaintext; never commit, never paste into a chat.\n"


class _StringLoader(yaml.SafeLoader):
    """YAML loader where every scalar stays a string.

    Plain `yaml.safe_load` turns `no` into False and `0301234` into an octal int, silently
    changing a stored value. Here they stay `no` and `0301234`.
    """


_StringLoader.yaml_implicit_resolvers = {}


def _load_strings(text: str):
    return yaml.load(text, Loader=_StringLoader)  # noqa: S506 (a SafeLoader subclass)


def _split_marker(data: dict, where: str) -> tuple[dict, int]:
    """Separate the `format:` marker from the entries. Lenient: only a whole number counts as a
    marker (tokens are UPPER_CASE, so it never collides); anything else stays an entry as before."""
    marker = data.get(FORMAT_KEY)
    if isinstance(marker, str) and marker.strip().isdigit():
        return {k: v for k, v in data.items() if k != FORMAT_KEY}, file_format(marker, where)
    return data, BASELINE_FORMAT


def read_vault_text(path: Path) -> str:
    """The YAML text of a vault file, decrypted first when it is `tokens.yaml.age`."""
    if encryption.is_encrypted(path):
        return encryption.decrypt_file(path)
    return path.read_text(encoding="utf-8-sig")


def vault_format(path: Path) -> int:
    """The format version of a vault file (no marker: the baseline). Refuses newer formats."""
    data = _load_strings(read_vault_text(path)) or {}
    return _split_marker(data, str(path))[1] if isinstance(data, dict) else BASELINE_FORMAT


def _fold_char(ch: str) -> str:
    """One character, compatibility-decomposed, accents dropped, case-folded (ς -> σ, ß -> ss)."""
    decomposed = unicodedata.normalize("NFKD", ch)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


# Invisible characters that don't change how a name reads: zero-width space/joiners, word joiner,
# soft hyphen, bidi marks, BOM (all category Cf), plus variation selectors and the combining
# grapheme joiner. Inside a name they would otherwise hide it from matching ("Rob​in").
_INVISIBLE_RANGES = ((0x034F, 0x034F), (0x180B, 0x180F), (0xFE00, 0xFE0F), (0xE0100, 0xE01EF))


def ignorable(ch: str) -> bool:
    """True for an invisible formatting character that matching skips (see `_fold`)."""
    if unicodedata.category(ch) == "Cf":
        return True
    code = ord(ch)
    return any(lo <= code <= hi for lo, hi in _INVISIBLE_RANGES)


def strip_ignorable(text: str) -> str:
    return "".join(ch for ch in text if not ignorable(ch))


def _fold(text: str, invisible: str = "") -> tuple[str, list[int]]:
    """Folded text plus, for each folded character, the index of the original character it came from.

    Matching runs on the folded text, replacements are applied to the original, so accents,
    case, final sigma, composed or decomposed forms and invisible characters never decide
    whether a value is found. Invisible characters fold to `invisible`: dropped by default (so
    "Rob​in" matches "Robin"), or a space when they may separate words ("Hi​Robin").
    """
    out: list[str] = []
    origin: list[int] = []
    for i, ch in enumerate(text):
        folded = invisible if ignorable(ch) else _fold_char(ch)
        out.append(folded)
        origin.extend([i] * len(folded))
    return "".join(out), origin


# Look-alike letters (UTS #39 confusables, pruned: see scripts/generate_confusables.py). After
# folding, each one is translated to the Latin or Greek letter it passes for (its prototype), so
# "Rоbin" with a Cyrillic о reads "robin". The translation is one character for one, so the origin
# map still points at the text as written. A few letters pass for two (Greek η: `H` and `n`), so
# there is a second translation that takes the other one.
_PRIMARY = str.maketrans({key: protos[0] for key, protos in PROTOTYPES.items()})
_SECONDARY = str.maketrans({key: protos[1 if len(protos) > 1 else 0] for key, protos in PROTOTYPES.items()})
_AMBIGUOUS = frozenset(key for key, protos in PROTOTYPES.items() if len(protos) > 1)


@lru_cache(maxsize=8192)
def _skeletons(folded: str) -> tuple[str, str]:
    """`folded` with look-alikes translated to their first and to their second prototype.

    One step only: a prototype is never translated again, so `h` and `n` (both like Greek `η`)
    never become one letter."""
    primary = folded.translate(_PRIMARY)
    if not _AMBIGUOUS.intersection(folded):
        return primary, primary
    return primary, folded.translate(_SECONDARY)


def _foldings(text: str) -> list[tuple[str, list[int], int | None]]:
    """The forms to match against: (skeleton, origin map, which prototype: 0, 1, or None for either).

    One form, or two when the text holds invisible characters (dropped, or read as a space), each
    doubled when the text holds a letter that passes for two different ones."""
    folds = [_fold(text), _fold(text, " ")] if any(ignorable(ch) for ch in text) else [_fold(text)]
    out: list[tuple[str, list[int], int | None]] = []
    for folded, origin in folds:
        primary, secondary = _skeletons(folded)
        if primary == secondary:
            out.append((primary, origin, None))
        else:
            out += [(primary, origin, 0), (secondary, origin, 1)]
    return out


@lru_cache(maxsize=8192)
def _norm(value: str) -> str:
    return _fold(" ".join(str(value).split()))[0]


@lru_cache(maxsize=4096)
def _script(ch: str) -> str:
    """The script of a letter as Unicode names it ("LATIN", "GREEK", "CYRILLIC"); "" for anything else.

    Compatibility forms count as their plain letter (fullwidth `Ａ` is Latin)."""
    folded = _fold_char(ch)
    if not folded or not folded[0].isalpha():
        return ""
    return unicodedata.name(folded[0], "").split(" ")[0]


def alphabets(text: str) -> frozenset[str]:
    """The scripts the letters of `text` are written in, e.g. {"LATIN", "CYRILLIC"} for "Rоbin"."""
    return frozenset(s for s in map(_script, text) if s)


_GAP = re.compile(WORD_GAP)


def _spoof_of(value: str, found: str) -> bool:
    """Whether `found`, which matches stored `value` once look-alikes are translated, is that value.

    Same folded text: yes, as before. Otherwise every differing letter must come from another
    alphabet (or be an accented Latin letter such as `ı` or `ø` standing for a plain one), so
    letters of one alphabet never merge (Greek `θ` and `ο` both look like `o` but stay distinct),
    and the match must not be a whole word in another alphabet: Greek `και` is not the name
    `Kai`, and a Greek name never matches Latin text of its own.
    """
    want, got = _GAP.sub("", _norm(value)), _GAP.sub("", _norm(found))
    if want == got:
        return True
    if len(want) == len(got):
        for x, y in zip(got, want, strict=True):
            if x != y and _script(x) == _script(y) and x.isascii() == y.isascii():
                return False
    stored, written = alphabets(value), alphabets(found)
    return not (len(stored) == 1 and len(written) == 1 and stored != written)


def _compile(skeleton_parts: list[str]) -> re.Pattern:
    pattern = WORD_GAP.join(re.escape(part) for part in skeleton_parts)
    return re.compile(rf"(?<![\w{{]){pattern}(?![\w}}])")


@lru_cache(maxsize=4096)
def _value_patterns(value: str) -> tuple[re.Pattern, re.Pattern | None]:
    """Patterns for a stored value on the first and second skeleton (None: same as the first)."""
    parts = [_skeletons(_fold(part)[0]) for part in value.split()]
    primary = _compile([p for p, _ in parts])
    if all(p == s for p, s in parts):
        return primary, None
    return primary, _compile([s for _, s in parts])


def tokens_in(text: str) -> set[str]:
    """Tokens used in `text`, ignoring HTML comments (template hints)."""
    return set(TOKEN.findall(re.sub(r"<!--.*?-->", "", text, flags=re.S)))


def token_name(raw: str) -> str:
    name = re.sub(r"[^A-Z0-9]+", "_", raw.strip().strip("{}").upper()).strip("_")
    if not TOKEN_NAME.match(name):
        raise VeilkeepError(f"invalid token name {raw!r} (use a role like PARTNER or CITY_HOME)")
    return name


class Vault:
    def __init__(self, path: Path | None, *, work_only: bool = False):
        self.path = path
        self.values: dict[str, str] = {}
        self._raw: dict = {}
        if path is not None and path.exists():
            try:
                data = _load_strings(read_vault_text(path)) or {}
            except yaml.YAMLError as exc:
                # Never echo the YAML error itself: it quotes the offending line, i.e. a real value,
                # and this message can reach an app (and the access log).
                raise VeilkeepError(f"{path} is not valid YAML ({yaml_position(exc)})") from None
            if not isinstance(data, dict):
                raise VeilkeepError(f"{path} must be a mapping of TOKEN -> value")
            data, version = _split_marker(data, str(path))
            require_current(version, str(path))
            self._raw = data
            for name, entry in data.items():
                if isinstance(entry, dict):
                    if str(entry.get("work", "")).strip().lower() in {"true", "yes", "on"}:
                        entry["work"] = True  # the one boolean in the format
                    elif "work" in entry:
                        entry["work"] = False
                    value = entry.get("value", "")
                else:
                    # Plain strings are the normal case; anything else is kept as before (its text
                    # form) so an existing vault never stops loading.
                    value = entry if isinstance(entry, str) else str(entry)
                self.values[str(name)] = value
            if work_only:
                # Work apps never keep private entries: drop them right after the file is parsed.
                self._raw = {n: r for n, r in self._raw.items() if self.work_allowed(n)}
                self.values = {n: v for n, v in self.values.items() if n in self._raw}

    @property
    def configured(self) -> bool:
        return self.path is not None

    def work_allowed(self, name: str) -> bool:
        """True when the vault entry is marked `work: true`, i.e. fine to fill for a work app."""
        entry = self._raw.get(name)
        return isinstance(entry, dict) and entry.get("work") is True

    def match(self, value: str) -> str | None:
        """The token already standing for `value`: same folded text, or the same with look-alike
        letters from another alphabet mixed in (as `tokenize` would find it)."""
        wanted = _norm(value)
        wanted_skeletons = _skeletons(wanted)
        for name, v in self.values.items():
            stored = _norm(v)
            if stored == wanted:
                return name
            if any(a == b for a, b in zip(wanted_skeletons, _skeletons(stored), strict=True)) and _spoof_of(v, value):
                return name
        return None

    def add(self, token: str, value: str) -> bool:
        """Store a new name. Returns False when the value is already stored (under any token)."""
        if not self.configured:
            raise VeilkeepError("no vault_dir configured, so new names can't be stored")
        value = " ".join(value.split())
        if not value:
            raise VeilkeepError(f"empty value for {{{{{token}}}}}")
        if "{{" in value or "}}" in value:
            # A value shaped like a placeholder would rewrite existing placeholders on every save.
            raise VeilkeepError(f"the value for {{{{{token}}}}} contains '{{{{' or '}}}}'; pass the real value, not a placeholder")
        if self.match(value):
            return False
        if token in self.values:
            raise VeilkeepError(f"{{{{{token}}}}} already stands for someone or something else; pick another name")
        self.values[token] = value
        self._raw[token] = value
        return True

    def save(self) -> None:
        if self.path is None:
            raise VeilkeepError("no vault_dir configured")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        os.chmod(self.path.parent, 0o700)
        body = yaml.safe_dump(self._raw, sort_keys=True, allow_unicode=True) if self._raw else ""
        text = HEADER + f"{FORMAT_KEY}: {writing_format()}\n" + body
        if encryption.is_encrypted(self.path):
            encryption.encrypt_to_file(self.path, text)
        else:
            atomic_write(self.path, text, mode=0o600)

    def _patterns(self):
        # Longest values first, so "Robin Example" wins over "Robin".
        for name, value in sorted(self.values.items(), key=lambda kv: -len(kv[1])):
            if len(value.strip()) >= MIN_VALUE_LEN:
                yield name, value

    @staticmethod
    def _spans(value: str, text: str, foldings: list[tuple[str, list[int], int | None]]) -> list[tuple[int, int]]:
        """Where `value` is found, as merged (start, end) ranges of the original text."""
        patterns = _value_patterns(value)
        found = []
        for skeleton, origin, which in foldings:
            if which is None:
                todo = [p for p in patterns if p is not None]
            else:
                todo = [patterns[which] or patterns[0]]
            for pattern in todo:
                for m in pattern.finditer(skeleton):
                    a, b = origin[m.start()], origin[m.end() - 1] + 1
                    if _spoof_of(value, text[a:b]):
                        found.append((a, b))
        found.sort()
        merged: list[tuple[int, int]] = []
        for a, b in found:
            if merged and a < merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        return merged

    def tokenize(self, text: str) -> tuple[str, list[str]]:
        """Replace known real values with their tokens. Returns (text, tokens used)."""
        used = []
        foldings = _foldings(text)  # folded once, again only after a replacement
        for name, value in self._patterns():
            spans = self._spans(value, text, foldings)
            if not spans:
                continue
            used.append(name)
            pieces, last = [], 0
            for a, b in spans:
                pieces.append(text[last:a])
                pieces.append(f"{{{{{name}}}}}")
                last = b
            pieces.append(text[last:])
            text = "".join(pieces)
            foldings = _foldings(text)
        return text, sorted(used)

    def leaks(self, text: str) -> list[str]:
        """Tokens whose real value appears in `text` (as `tokenize` would find it)."""
        foldings = _foldings(text)
        return sorted(name for name, value in self._patterns() if self._spans(value, text, foldings))

    def fill(self, text: str) -> tuple[str, list[str], list[str]]:
        """Replace tokens with real values. Returns (text, filled, unknown)."""
        filled, unknown = set(), set()

        def sub(match: re.Match) -> str:
            name = match.group(1)
            if name in self.values:
                filled.add(name)
                return self.values[name]
            unknown.add(name)
            return match.group(0)

        return TOKEN.sub(sub, text), sorted(filled), sorted(unknown)
