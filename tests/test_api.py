import os

import pytest

from veilkeep import api, store
from veilkeep.store import VeilkeepError
from veilkeep.vault import Vault


def facts(paths, topic):
    return store.load(paths.data_dir, topic).facts()


def test_read_overview_lists_topics(paths):
    overview = api.read(paths)
    assert "Mid 40s" in overview
    assert "- finance (" in overview and "- career (" in overview


def test_work_mode_hides_private_topics(paths):
    overview = api.read(paths, work=True)
    assert "- career (" in overview
    assert "- finance (" not in overview and "- family (" not in overview
    # A private topic looks exactly like one that doesn't exist.
    assert api.read(paths, "finance", work=True) == api.read(paths, "no-such-topic", work=True).replace("no-such-topic", "finance")
    assert "Product designer" in api.read(paths, "career", work=True)


def test_remember_tokenizes_known_names(paths):
    result = api.remember(paths, "Family", "robin example started yoga", section="Partner")
    assert result["saved"] == "{{PARTNER}} started yoga"
    assert "{{PARTNER}} started yoga" in facts(paths, "family")


def test_remember_with_new_names(paths):
    result = api.remember(
        paths, "family", "Maria moved to Lyon", new_names={"{{SISTER}}": "Maria", "CITY_SISTER": "Lyon"}
    )
    assert result["saved"] == "{{SISTER}} moved to {{CITY_SISTER}}"
    assert sorted(result["new_names"]) == ["CITY_SISTER", "SISTER"]
    vault = Vault(paths.vault_file)
    assert vault.values["SISTER"] == "Maria"
    if os.name == "posix":  # Windows has no POSIX permission bits
        assert (paths.vault_file.stat().st_mode & 0o777) == 0o600
    # The long-form entry survived the rewrite.
    assert "note: day-to-day bank" in paths.vault_file.read_text(encoding="utf-8")


def test_remember_rejects_unknown_token(paths):
    with pytest.raises(VeilkeepError, match="SISTER"):
        api.remember(paths, "family", "{{SISTER}} likes jazz")


def test_new_name_cannot_reuse_a_token(paths):
    with pytest.raises(VeilkeepError, match="already stands for"):
        api.remember(paths, "family", "x", new_names={"PARTNER": "Someone Else"})


def test_remember_creates_private_topic_in_personal_mode(paths):
    api.remember(paths, "Pets", "Adopted a dog")
    pets = store.load(paths.data_dir, "pets")
    assert pets.private and pets.facts() == ["Adopted a dog"]


def test_work_mode_cannot_write_private_but_creates_public(paths):
    with pytest.raises(VeilkeepError, match="private"):
        api.remember(paths, "finance", "x", work=True)
    api.remember(paths, "Side projects", "Building persona", work=True)
    assert not store.load(paths.data_dir, "side-projects").private


def test_duplicate_is_reported(paths):
    with pytest.raises(VeilkeepError, match="already saved"):
        api.remember(paths, "finance", "Rent ~€1,150/month", section="Fixed costs")


def test_correct_replaces_and_removes(paths):
    api.correct(paths, "finance", "Rent ~€1,150/month", "Rent ~€1,200/month")
    assert "Rent ~€1,200/month" in facts(paths, "finance")
    api.correct(paths, "family", "Robin Example works at a hospital")  # real name in old is fine
    assert not any("hospital" in f for f in facts(paths, "family"))
    with pytest.raises(VeilkeepError, match="exactly"):
        api.correct(paths, "finance", "nope", "x")


def test_write_for_real_to_file(paths):
    result = api.write_for_real(paths, "Dear {{PARTNER}}, see you in {{CITY_HOME}}. {{MISSING}}", "file", "note")
    out = paths.state_dir / "outbox" / "note.txt"
    assert out.read_text(encoding="utf-8") == "Dear Robin Example, see you in Springfield. {{MISSING}}"
    assert result == {"written_to": str(out), "filled": ["CITY_HOME", "PARTNER"], "unknown": ["MISSING"], "chars": len("Dear Robin Example, see you in Springfield. {{MISSING}}")}
    if os.name == "posix":  # Windows has no POSIX permission bits
        assert (out.stat().st_mode & 0o777) == 0o600
