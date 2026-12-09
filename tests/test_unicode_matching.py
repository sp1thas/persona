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


# --- look-alike letters (UTS #39 confusables) -------------------------------------------------


@pytest.mark.parametrize(
    ("stored", "text"),
    [
        ("Harry", "Ηarry"),  # Greek capital eta for H
        ("Nick", "Νick"),  # Greek capital nu for N
        ("Ravi", "Raνi"),  # Greek small nu for v
        ("Ηλίας", "Hλίας"),  # Latin H in a Greek name
        ("Θεσσαλονίκη", "Θεσσαλoνίκη"),  # Latin o in a Greek name
        ("Γιώργος", "Γιώpγος"),  # Latin p for rho
        ("Rex", "Rеx"),  # Cyrillic е
    ],
)
def test_look_alikes_from_another_alphabet_match(tmp_path, stored, text):
    vault = make(tmp_path, NAME=stored)
    assert vault.tokenize(f"with {text} today")[0] == "with {{NAME}} today"
    assert vault.leaks(text) == ["NAME"]
    assert vault.add("OTHER", text) is False  # already stored, under NAME


def test_a_whole_word_in_another_alphabet_is_a_different_word(tmp_path):
    vault = make(tmp_path, NAME="Kai", OTHER="Anna")
    # Greek "και" ("and") and "Αννα" look like Latin letters, but are written wholly in Greek.
    assert vault.tokenize("ο Νίκος και η Αννα")[0] == "ο Νίκος και η Αννα"
    assert vault.tokenize("Кай")[0] == "Кай"  # wholly Cyrillic
    assert vault.tokenize("Kаi")[0] == "{{NAME}}"  # mixed: a spoof


def test_greek_and_latin_names_in_one_vault_stay_apart(tmp_path):
    vault = make(tmp_path, GR="Νίκος", LA="Nikos", GR2="Άννα", LA2="Anna")
    assert set(vault.values) == {"GR", "LA", "GR2", "LA2"}
    assert vault.tokenize("Νίκος, Nikos, Άννα, Anna")[0] == "{{GR}}, {{LA}}, {{GR2}}, {{LA2}}"


def test_letters_of_one_alphabet_never_merge(tmp_path):
    # Greek θ, ο and σ all resemble Latin o, but are different letters in a Greek name.
    vault = make(tmp_path, NAME="Θάνος")
    assert vault.tokenize("Οάνος Θάνοο")[0] == "Οάνος Θάνοο"
    # ASCII letters and digits are never remapped: 0/O, 1/l and rn/m stay distinct.
    vault = make(tmp_path / "b", A="Bob", B="Sam", C="Will")
    assert vault.tokenize("B0b Sarn Wi1l")[0] == "B0b Sarn Wi1l"
    vault = make(tmp_path / "c", A="Sarn")
    assert vault.tokenize("Sam")[0] == "Sam"


def test_confusables_table_is_pruned_to_single_letters():
    from veilkeep._confusables import PROTOTYPES

    assert len(PROTOTYPES) > 100
    for key, protos in PROTOTYPES.items():
        assert len(key) == 1 and not key.isascii() and key == key.casefold()
        assert protos and key not in protos and all(p.isalnum() for p in protos)
    assert PROTOTYPES["о"] == "o" and PROTOTYPES["ı"] == "i"  # Cyrillic о, dotless ı
    assert "m" not in PROTOTYPES  # no multi-character prototypes (m -> rn)
