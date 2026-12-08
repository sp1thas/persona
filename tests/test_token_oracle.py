import json

import pytest

from veilkeep import api


def _work_remember(paths, fact, **kw):
    return api.remember(paths, "work-notes", fact, work=True, **kw)


def test_work_mode_never_matches_a_private_value(paths):
    result = _work_remember(paths, "Robin Example likes jazz", keep=["Robin Example"])
    assert "{{PARTNER}}" not in result["saved"]  # the token is not revealed to the caller
    assert "PARTNER" not in json.dumps(result)


def test_personal_mode_still_tokenises(paths):
    assert api.remember(paths, "family", "Robin Example likes jazz")["saved"] == "{{PARTNER}} likes jazz"


def test_unknown_token_error_is_identical_for_private_and_missing_tokens(paths):
    with pytest.raises(api.VeilkeepError) as private:
        _work_remember(paths, "Plan with {{PARTNER}}")
    with pytest.raises(api.VeilkeepError) as missing:
        _work_remember(paths, "Plan with {{NOBODY_HERE}}")
    assert str(private.value).replace("PARTNER", "T") == str(missing.value).replace("NOBODY_HERE", "T")


def test_work_apps_cannot_add_names_so_collisions_cannot_be_probed(paths):
    messages = set()
    for token, value in [("PARTNER", "anything"), ("BRAND_NEW", "Robin Example"), ("BRAND_NEW", "Zed Quux")]:
        with pytest.raises(api.VeilkeepError) as caught:
            _work_remember(paths, "note", new_names={token: value})
        messages.add(str(caught.value))
    assert len(messages) == 1
    assert "Zed Quux" not in (paths.vault_dir / "tokens.yaml").read_text(encoding="utf-8")


def test_correct_in_work_mode_does_not_acknowledge_private_values(paths):
    api.remember(paths, "work-notes", "Weekly sync on Mondays", work=True)
    result = api.correct(paths, "work-notes", "Weekly sync on Mondays", "Weekly sync with Robin Example on Mondays", keep=["Robin Example"], work=True)
    assert "PARTNER" not in json.dumps(result)


def test_candidate_refusal_is_identical_for_private_and_unknown_values(paths):
    """The proposal never depends on the vault, so it can't reveal that a value is stored."""
    for text in ("Robin Example likes jazz", "Zed Quux likes jazz"):
        with pytest.raises(api.Unconfirmed) as exc:
            _work_remember(paths, text)
        assert "PARTNER" not in str(exc.value)
