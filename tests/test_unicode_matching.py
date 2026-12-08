"""Accent-insensitive, case-folded matching, Greek included (synthetic names only)."""

from __future__ import annotations

import unicodedata

import pytest

from veilkeep.vault import Vault


def make(tmp_path, **values):
    vault = Vault(tmp_path / "tokens.yaml")
    for token, value in values.items():
        vault.add(token, value)
    return vault


@pytest.mark.parametrize(
    "text",
    [
        "Ο Γιώργος Παπαδάκης ήρθε",
        "Ο ΓΙΩΡΓΟΣ ΠΑΠΑΔΑΚΗΣ ήρθε",
        "Ο Γιωργος Παπαδακης ήρθε",
        "Ο γιώργος παπαδάκης ήρθε",
    ],
)
def test_greek_accents_and_case(tmp_path, text):
    out, used = make(tmp_path, PARTNER="Γιώργος Παπαδάκης").tokenize(text)
    assert out == "Ο {{PARTNER}} ήρθε"
    assert used == ["PARTNER"]


def test_final_sigma_both_ways(tmp_path):
    vault = make(tmp_path, PARTNER="Νίκος")
    assert vault.tokenize("ΝΙΚΟΣ και Νίκοσ και Νίκος")[0] == "{{PARTNER}} και {{PARTNER}} και {{PARTNER}}"
    vault = make(tmp_path / "b", PARTNER="Νικοσ")
    assert vault.tokenize("Νίκος")[0] == "{{PARTNER}}"


def test_composed_and_decomposed_forms(tmp_path):
    vault = make(tmp_path, CITY="Zürich")
    for form in ("NFC", "NFD"):
        text = unicodedata.normalize(form, "Lives in Zürich today")
        assert vault.tokenize(text)[0] == "Lives in {{CITY}} today"
    assert vault.tokenize("lives in zurich")[0] == "lives in {{CITY}}"


def test_replacement_keeps_surrounding_text_intact(tmp_path):
    vault = make(tmp_path, CITY="Zürich")
    text = "Ünïcode Zürich, ΑΒΓ ß"
    assert vault.tokenize(text)[0] == "Ünïcode {{CITY}}, ΑΒΓ ß"


def test_boundaries_still_hold(tmp_path):
    vault = make(tmp_path, PARTNER="Νίκος")
    # Part of a longer word (an inflected form) is not replaced: no stemming by design.
    assert vault.tokenize("Νικόλας")[0] == "Νικόλας"
    assert vault.tokenize("ΝικοςΝικος")[0] == "ΝικοςΝικος"
    assert vault.tokenize("{{NIKOS}} Νίκος")[0] == "{{NIKOS}} {{PARTNER}}"


def test_leaks_and_match_use_the_same_folding(tmp_path):
    vault = make(tmp_path, PARTNER="Γιώργος")
    assert vault.leaks("ο ΓΙΩΡΓΟΣ") == ["PARTNER"]
    assert vault.match("γιωργος") == "PARTNER"
    assert vault.add("OTHER", "ΓΙΏΡΓΟΣ") is False


def test_longest_value_still_wins(tmp_path):
    vault = make(tmp_path, FIRST="Robin", FULL="Robin Éxample")
    assert vault.tokenize("robin example and Robin")[0] == "{{FULL}} and {{FIRST}}"
