"""Candidate detection: what it proposes, what it ignores, and how well (synthetic text only)."""

from __future__ import annotations

import pytest

from veilkeep import api, store
from veilkeep.detect import Candidate, find

# (text, expected candidates). Every value is made up; the IBANs are the published example numbers.
CORPUS = [
    ("Anna Example lives in Athens", {("name", "Anna Example"), ("name", "Athens")}),
    ("Reach me at anna@example.org", {("email", "anna@example.org")}),
    ("Phone is +30 210 123 4567", {("phone", "+30 210 123 4567")}),
    ("Mobile 0690 123 4567 after six", {("phone", "0690 123 4567")}),
    ("IBAN GB82 WEST 1234 5698 7654 32", {("iban", "GB82 WEST 1234 5698 7654 32")}),
    ("Pays rent from GR16 0110 1250 0000 0001 2300 695", {("iban", "GR16 0110 1250 0000 0001 2300 695")}),
    ("Ο Γιώργος Παπαδάκης μένει στη Θεσσαλονίκη", {("name", "Γιώργος Παπαδάκης"), ("name", "Θεσσαλονίκη")}),
    ("Meets Robin Example on Fridays", {("name", "Robin Example")}),
    ("Works at Acme Corp since 2019", {("name", "Acme Corp")}),
    ("Writes to Sam at sam.test@example.net", {("name", "Sam"), ("email", "sam.test@example.net")}),
    # Nothing to find
    ("Prefers tea over coffee", set()),
    ("{{SISTER}} lives in {{CITY_SISTER}}", set()),
    ("Likes jazz. Plays piano on Monday", set()),
    ("Born 2001-02-03, moved in May", set()),
    ("Budget is 1200 euros a month", set()),
    ("Version 3.11.4 is installed", set()),
    ("Sleeps from 23:00 to 07:00", set()),
    ("The invoice number is 123456789012", set()),
]


def _score():
    tp = fp = fn = 0
    for text, expected in CORPUS:
        got = {(c.kind, c.value) for c in find(text)}
        tp += len(got & expected)
        fp += len(got - expected)
        fn += len(expected - got)
    return tp / (tp + fp), tp / (tp + fn)


def test_corpus_precision_and_recall():
    precision, recall = _score()
    print(f"candidate detection on the sample corpus: precision {precision:.2f}, recall {recall:.2f}")
    assert precision >= 0.9
    assert recall >= 0.9


def test_iban_needs_a_valid_checksum():
    assert not [c for c in find("GB82 WEST 1234 5698 7654 33") if c.kind == "iban"]


def test_tokens_and_dates_are_not_candidates():
    assert find("{{PARTNER}} was born on 03/02/2001") == []


def test_sentence_start_word_alone_is_not_a_name():
    assert find("Likes coffee") == []
    assert find("Likes coffee, says Anna") == [Candidate("name", "Anna")]


def test_repeats_are_listed_once():
    assert find("Anna Example and Anna Example") == [Candidate("name", "Anna Example")]


# --- wired into remember / correct ---------------------------------------------------------

def test_remember_refuses_candidates_and_saves_nothing(paths):
    before = store.load(paths.data_dir, "family").body
    with pytest.raises(api.Unconfirmed) as exc:
        api.remember(paths, "family", "Cousin Alex Sample can be reached at alex@example.org")
    assert {c.kind for c in exc.value.candidates} == {"name", "email"}
    assert store.load(paths.data_dir, "family").body == before
    assert "alex@example.org" not in paths.vault_file.read_text()  # nothing tokenised either


def test_confirming_with_a_token_saves(paths):
    out = api.remember(paths, "family", "{{COUSIN}} can be reached at {{EMAIL_COUSIN}}",
                       new_names={"COUSIN": "Alex Sample", "EMAIL_COUSIN": "alex@example.org"})
    assert out["saved"] == "{{COUSIN}} can be reached at {{EMAIL_COUSIN}}"


def test_keep_saves_as_written(paths):
    out = api.remember(paths, "family", "Likes visiting Paris", keep=["paris"])
    assert out["saved"] == "Likes visiting Paris"


def test_correct_checks_the_new_text_only(paths):
    api.remember(paths, "family", "Likes visiting Paris", keep=["Paris"])
    with pytest.raises(api.Unconfirmed):
        api.correct(paths, "family", "Likes visiting Paris", "Likes visiting Rome")
    out = api.correct(paths, "family", "Likes visiting Paris", "Likes visiting Rome", keep=["Rome"])
    assert out["new"] == "Likes visiting Rome"
