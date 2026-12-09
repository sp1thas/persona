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
from pathlib import Path

import yaml

from veilkeep import encryption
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


def _foldings(text: str) -> list[tuple[str, list[int]]]:
    """The folded forms to match against: one, or two when the text holds invisible characters."""
    if any(ignorable(ch) for ch in text):
        return [_fold(text), _fold(text, " ")]
    return [_fold(text)]


def _norm(value: str) -> str:
    return _fold(" ".join(str(value).split()))[0]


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
        wanted = _norm(value)
        return next((name for name, v in self.values.items() if _norm(v) == wanted), None)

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
                pattern = WORD_GAP.join(re.escape(_fold(part)[0]) for part in value.split())
                yield name, re.compile(rf"(?<![\w{{]){pattern}(?![\w}}])")

    @staticmethod
    def _spans(pattern: re.Pattern, foldings: list[tuple[str, list[int]]]) -> list[tuple[int, int]]:
        """Where `pattern` matches, as merged (start, end) ranges of the original text."""
        found = sorted(
            (origin[m.start()], origin[m.end() - 1] + 1)
            for folded, origin in foldings
            for m in pattern.finditer(folded)
        )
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
        for name, pattern in self._patterns():
            spans = self._spans(pattern, foldings)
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
        foldings = [folded for folded, _ in _foldings(text)]
        return sorted(name for name, pattern in self._patterns() if any(pattern.search(f) for f in foldings))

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
