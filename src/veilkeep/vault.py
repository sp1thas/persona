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
)

TOKEN = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")
TOKEN_NAME = re.compile(r"^[A-Z][A-Z0-9_]*$")
# Values shorter than this collide with ordinary words too often to replace automatically.
MIN_VALUE_LEN = 3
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


def _fold(text: str) -> tuple[str, list[int]]:
    """Folded text plus, for each folded character, the index of the original character it came from.

    Matching runs on the folded text, replacements are applied to the original, so accents,
    case, final sigma and composed or decomposed forms never decide whether a value is found.
    """
    out: list[str] = []
    origin: list[int] = []
    for i, ch in enumerate(text):
        folded = _fold_char(ch)
        out.append(folded)
        origin.extend([i] * len(folded))
    return "".join(out), origin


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
                raise VeilkeepError(f"{path} is not valid YAML ({exc})") from None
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
                pattern = r"\s+".join(re.escape(_fold(part)[0]) for part in value.split())
                yield name, re.compile(rf"(?<![\w{{]){pattern}(?![\w}}])")

    def tokenize(self, text: str) -> tuple[str, list[str]]:
        """Replace known real values with their tokens. Returns (text, tokens used)."""
        used = []
        for name, pattern in self._patterns():
            folded, origin = _fold(text)
            spans = [(m.start(), m.end()) for m in pattern.finditer(folded)]
            if not spans:
                continue
            used.append(name)
            pieces, last = [], 0
            for start, end in spans:
                a, b = origin[start], origin[end - 1] + 1
                pieces.append(text[last:a])
                pieces.append(f"{{{{{name}}}}}")
                last = b
            pieces.append(text[last:])
            text = "".join(pieces)
        return text, sorted(used)

    def leaks(self, text: str) -> list[str]:
        """Tokens whose real value appears verbatim in `text`."""
        return sorted(name for name, pattern in self._patterns() if pattern.search(_fold(text)[0]))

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
