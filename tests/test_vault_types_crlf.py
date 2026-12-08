import pytest

from veilkeep import api, store
from veilkeep.vault import Vault


def write_vault(tmp_path, text):
    file = tmp_path / "tokens.yaml"
    file.write_text(text, encoding="utf-8")
    return file


@pytest.mark.parametrize("value", ["no", "yes", "0301234", "1e3", "null", "~", "2026-01-02", "0x1F", "12:30", "true"])
def test_ambiguous_yaml_values_stay_strings(tmp_path, value):
    vault = Vault(write_vault(tmp_path, f"PHONE: {value}\nCODE: {{value: {value}, note: n}}\n"))
    assert vault.values == {"PHONE": value, "CODE": value}


def test_ambiguous_values_round_trip_unchanged(paths):
    vault = Vault(paths.vault_file)
    vault.add("PIN", "no")
    vault.add("PHONE", "0301234")
    vault.save()
    again = Vault(paths.vault_file)
    assert again.values["PIN"] == "no" and again.values["PHONE"] == "0301234"
    assert again.values["PARTNER"] == "Robin Example"  # existing entries untouched


def test_work_flag_survives_a_round_trip(tmp_path):
    file = write_vault(tmp_path, "CITY: {value: Springfield, work: true}\nPARTNER: Robin Example\n")
    vault = Vault(file)
    assert vault.work_allowed("CITY") and not vault.work_allowed("PARTNER")
    vault.add("NEW_ONE", "Zed Quux")
    vault.save()
    again = Vault(file)
    assert again.work_allowed("CITY") and not again.work_allowed("NEW_ONE")


def test_unusual_entry_shapes_still_load(tmp_path):
    vault = Vault(write_vault(tmp_path, "LISTY: [a, b]\nPLAIN: Robin Example\n"))
    assert vault.values["PLAIN"] == "Robin Example" and "LISTY" in vault.values


def test_invalid_yaml_gives_a_clear_error(tmp_path):
    with pytest.raises(store.VeilkeepError, match="not valid YAML"):
        Vault(write_vault(tmp_path, "PARTNER: 'unterminated\n"))


CRLF_TOPIC = "---\r\ndescription: Hobbies\r\nprivate: false\r\n---\r\n# Hobbies\r\n\r\n## Notes\r\n- likes jazz\r\n- plays chess\r\n"


def test_crlf_topic_parses(tmp_path):
    meta, body = store.parse(CRLF_TOPIC)
    assert meta == {"description": "Hobbies", "private": False}
    assert "\r" not in body and "- likes jazz" in body


def test_bom_and_trailing_spaces_in_front_matter(tmp_path):
    meta, body = store.parse("﻿---  \ndescription: x\n---  \nbody\n")
    assert meta == {"description": "x"} and body == "body\n"


def test_crlf_topic_file_loads_and_saves(paths):
    path = store.topic_path(paths.data_dir, "hobbies")
    path.write_bytes(CRLF_TOPIC.encode("utf-8"))
    result = api.correct(paths, "hobbies", "likes jazz", "likes blues")
    assert result["new"] == "likes blues"
    topic = store.load(paths.data_dir, "hobbies")
    assert topic.meta["description"] == "Hobbies"
    assert "- likes blues" in topic.body and "- plays chess" in topic.body


def test_replace_fact_tolerates_whitespace_and_suggests_close_matches():
    body = "## Notes\n- likes   jazz\n- plays chess\n"
    assert "likes blues" in store.replace_fact(body, "likes jazz", "likes blues")
    with pytest.raises(store.VeilkeepError, match="Did you mean 'plays chess'"):
        store.replace_fact(body, "plays chess!", "x")
    with pytest.raises(store.VeilkeepError, match="copy the line exactly"):
        store.replace_fact(body, "zzzzzz", "x")
