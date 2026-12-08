"""Tokenisation edge cases and a small benchmark over tests/data/tokenisation_corpus.yaml."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import yaml

from veilkeep.vault import Vault

CORPUS = yaml.safe_load((Path(__file__).parent / "data" / "tokenisation_corpus.yaml").read_text(encoding="utf-8"))


def _vault(tmp_path, values: dict[str, str]) -> Vault:
    vault = Vault(tmp_path / "tokens.yaml")
    for token, value in values.items():
        assert vault.add(token, value)
    return vault


@pytest.mark.parametrize("case", CORPUS["cases"], ids=lambda c: c["text"][:40] or "<empty>")
def test_corpus_case(tmp_path, case):
    assert _vault(tmp_path, CORPUS["vault"]).tokenize(case["text"])[0] == case["expect"]


def test_benchmark_score(tmp_path):
    vault = _vault(tmp_path, CORPUS["vault"])
    passed = sum(vault.tokenize(c["text"])[0] == c["expect"] for c in CORPUS["cases"])
    gaps = 0
    for gap in CORPUS["known_gaps"]:
        gap_vault = _vault(tmp_path / gap["text"][:8].strip().replace(" ", "_"), gap["vault"])
        gaps += gap_vault.tokenize(gap["text"])[0] == gap["expect"]
    total = len(CORPUS["cases"])
    line = (
        f"tokenisation benchmark: {passed}/{total} cases ({passed / total:.0%}); "
        f"known gaps resolved: {gaps}/{len(CORPUS['known_gaps'])}"
    )
    print(line)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"### Tokenisation benchmark\n\n{line}\n")
    assert passed == total


# --- edge cases that are not tied to a corpus -------------------------------------------------

def test_values_shorter_than_three_characters_are_never_tokenised(tmp_path):
    vault = _vault(tmp_path, {"INITIALS": "Al", "TWO": "Jo"})
    assert vault.tokenize("Al and Jo")[0] == "Al and Jo"
    assert vault.leaks("Al and Jo") == []


def test_value_of_exactly_three_characters_is_tokenised(tmp_path):
    assert _vault(tmp_path, {"PET": "Rex"}).tokenize("Rex")[0] == "{{PET}}"


@pytest.mark.parametrize("value", ["a+b", "x.y", "[tag]", "^start$", "a|b", "c:\\dir", "(?i)x", "***", "a{2}"])
def test_regex_special_characters_are_literal(tmp_path, value):
    vault = _vault(tmp_path, {"SPECIAL": value})
    assert vault.tokenize(f"before {value} after")[0] == "before {{SPECIAL}} after"
    decoy = value.replace("+", "").replace("|", "")  # something a regex reading would also match
    if decoy != value and decoy.strip("*"):
        assert vault.tokenize(f"before {decoy} after")[0] == f"before {decoy} after"


def test_overlapping_values_prefer_the_longest(tmp_path):
    vault = _vault(tmp_path, {"A": "Example", "B": "Robin Example", "C": "Robin"})
    out, used = vault.tokenize("Robin Example, Robin, Example")
    assert out == "{{B}}, {{C}}, {{A}}"
    assert used == ["A", "B", "C"]


def test_inserted_tokens_are_not_rematched(tmp_path):
    vault = _vault(tmp_path, {"PET": "Rex", "OTHER": "PET"})
    assert vault.tokenize("Rex")[0] == "{{PET}}"


def test_tokenize_is_idempotent(tmp_path):
    vault = _vault(tmp_path, CORPUS["vault"])
    for case in CORPUS["cases"]:
        once = vault.tokenize(case["text"])[0]
        assert vault.tokenize(once)[0] == once


def test_fill_reverses_tokenize_for_exact_case(tmp_path):
    vault = _vault(tmp_path, {"PARTNER": "Anna", "CITY": "Zürich"})
    original = "Anna lives in Zürich"
    assert vault.fill(vault.tokenize(original)[0])[0] == original
