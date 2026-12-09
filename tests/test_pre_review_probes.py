"""Probes from the internal pre-review (docs/review/internal-pre-review.md), fake persona only.

Each test is named after its probe (P1, P2, ...). Probes for behaviour that already held are kept
as regression tests; probes that found a problem test the fix. Known limits are asserted as they
are (marked "limit"), so a fix shows up as a failing test to update along with docs/limits.md.
"""

from __future__ import annotations

import asyncio
import json
import time

import pytest

from veilkeep import api, check, detect, server, store
from veilkeep.store import VeilkeepError
from veilkeep.vault import Vault

ZW = "​"


def call(mcp, tool, **kwargs):
    result = asyncio.run(mcp.call_tool(tool, kwargs))
    return "\n".join(block.text for block in result.content)


def build(paths, work=False):
    overrides = {"data_dir": str(paths.data_dir), "vault_dir": str(paths.vault_dir), "state_dir": str(paths.state_dir)}
    return server.build(work=work, overrides=overrides)


def vault(paths) -> Vault:
    return Vault(paths.vault_file)


# --- P1-P5: invisible characters ------------------------------------------------------


@pytest.mark.parametrize(
    "char",
    ["​", "‌", "‍", "⁠", "­", "﻿", "‎", "‪", "️", "͏"],
)
def test_p1_invisible_character_inside_a_stored_name_is_still_tokenised(paths, char):
    out, used = vault(paths).tokenize(f"Met Rob{char}in Exam{char}ple today")
    assert out == "Met {{PARTNER}} today"
    assert used == ["PARTNER"]


def test_p2_invisible_character_between_words_still_separates_them(paths):
    assert vault(paths).tokenize(f"Hi{ZW}Robin Example")[0] == f"Hi{ZW}{{{{PARTNER}}}}"


def test_p3_remember_never_stores_a_zero_width_split_name(paths):
    result = api.remember(paths, "family", f"Rob{ZW}in Example likes jazz")
    assert result["saved"] == "{{PARTNER}} likes jazz"
    assert "Rob" not in (paths.data_dir / "topics" / "family.md").read_text(encoding="utf-8")


def test_p4_detection_sees_through_zero_width_characters_in_unstored_names(paths):
    assert [c.value for c in detect.find(f"Met Jo{ZW}hn Do{ZW}e today")] == ["John Doe"]
    with pytest.raises(api.Unconfirmed):
        api.remember(paths, "family", f"Met Jo{ZW}hn Do{ZW}e today")
    # `keep` with the visible form confirms it
    api.remember(paths, "family", f"Met Jo{ZW}hn Do{ZW}e today", keep=["John Doe"])


def test_p5_check_finds_a_zero_width_split_name_typed_by_hand(paths):
    family = paths.data_dir / "topics" / "family.md"
    family.write_text(family.read_text(encoding="utf-8") + f"- Rob{ZW}in Example called\n", encoding="utf-8")
    assert vault(paths).leaks(family.read_text(encoding="utf-8")) == ["PARTNER"]
    report = check.check(paths, fix=True)
    assert report["fixed"]
    assert "Rob" not in family.read_text(encoding="utf-8")


# --- P6-P7: compatibility forms and homoglyphs -------------------------------------------


@pytest.mark.parametrize("text", ["Ｒｏｂｉｎ Ｅｘａｍｐｌｅ", "𝐑𝐨𝐛𝐢𝐧 𝐄𝐱𝐚𝐦𝐩𝐥𝐞", "ROBIN EXAMPLE", "robin example"])
def test_p6_fullwidth_bold_and_case_variants_are_tokenised(paths, text):
    assert vault(paths).tokenize(text)[0] == "{{PARTNER}}"


@pytest.mark.parametrize(
    "spoofed",
    [
        "Rоbin Example",  # Cyrillic о
        "Rοbin Example",  # Greek omicron
        "RОBIN EXАMPLE",  # Cyrillic capital О and А
        "Rоbіn Ехаmрlе",  # Cyrillic о, і, х, а, р, е
        "Robin Εxample",  # Greek capital epsilon
        "Ｒоbin Example",  # fullwidth R with a Cyrillic о
    ],
)
def test_p7_look_alike_letters_from_other_alphabets_are_tokenised(paths, spoofed):
    assert vault(paths).tokenize(spoofed)[0] == "{{PARTNER}}"
    assert vault(paths).leaks(f"Dinner with {spoofed}") == ["PARTNER"]
    assert vault(paths).match(spoofed) == "PARTNER"


def test_p7_spoofed_name_is_saved_as_its_token(paths):
    result = api.remember(paths, "family", "Dinner with Rоbin Example")
    assert result["saved"] == "Dinner with {{PARTNER}}"
    assert "Rоbin" not in (paths.data_dir / "topics" / "family.md").read_text(encoding="utf-8")


def test_p7_single_mixed_script_word_at_sentence_start_is_flagged():
    assert detect.find("Rоbin likes jazz") == [detect.Candidate("name", "Rоbin")]
    assert detect.find("Robin likes jazz") == []  # a plain first word stays unflagged, as before


# --- P8-P11: splitting, joining, case, accents -----------------------------------------


@pytest.mark.parametrize(
    ("text", "expect"),
    [
        ("**Robin** Example", "**{{PARTNER}}"),
        ("*Robin* *Example*", "*{{PARTNER}}*"),
        ("Robin-Example", "{{PARTNER}}"),
        ("robin.example@mail.example", "{{PARTNER}}@mail.example"),
        ("Robin_Example", "{{PARTNER}}"),
        ("Robin\nExample", "{{PARTNER}}"),
        ("Robin Example", "{{PARTNER}}"),
        ("Robin  -  Example", "{{PARTNER}}"),
    ],
)
def test_p8_names_split_by_markup_joiners_or_lines_are_tokenised(paths, text, expect):
    assert vault(paths).tokenize(text)[0] == expect


def test_p8_joiners_do_not_glue_values_to_neighbouring_words(paths):
    assert vault(paths).tokenize("Robin Examples and xRobin Example")[0] == "Robin Examples and xRobin Example"


def test_p9_split_inside_a_word_by_markup_is_flagged_not_tokenised(paths):
    text = "Rob**in** Example"
    assert vault(paths).tokenize(text)[0] == text  # limit
    with pytest.raises(api.Unconfirmed):
        api.remember(paths, "family", f"Dinner with {text}")


def test_p10_turkish_dotted_capital_i_folds(tmp_path):
    v = Vault(tmp_path / "tokens.yaml")
    v.add("CITY", "Istanbul")
    assert v.tokenize("İSTANBUL")[0] == "{{CITY}}"
    assert v.tokenize("ıstanbul")[0] == "{{CITY}}"  # dotless ı passes for i (UTS #39)


def test_p11_limit_lowercase_unstored_names_are_not_flagged():
    assert detect.find("dinner with jane roe on friday") == []


# --- P12-P13: tokens that collide with names ---------------------------------------------


def test_p12_placeholder_shaped_values_are_refused(paths):
    with pytest.raises(VeilkeepError, match="placeholder"):
        api.remember(paths, "family", "{{SISTER}} visits", new_names={"SISTER": "{{PARTNER}}"})
    with pytest.raises(VeilkeepError):
        api.remember(paths, "family", "{{SISTER}} visits", new_names={"SISTER": "Jo }} x"})
    assert "SISTER" not in (paths.vault_dir / "tokens.yaml").read_text(encoding="utf-8")


def test_p13_a_value_that_spells_a_token_name_never_rewrites_placeholders(paths):
    api.remember(paths, "family", "{{PET}} sleeps", new_names={"PET": "Partner"})
    saved = api.remember(paths, "family", "{{PARTNER}} walks Partner daily")["saved"]
    assert saved == "{{PARTNER}} walks {{PET}} daily"


# --- P14-P17: work-mode leakage ----------------------------------------------------------


def _set_front_matter(paths, topic: str, front: str) -> None:
    path = paths.data_dir / "topics" / f"{topic}.md"
    body = store.parse(path.read_text(encoding="utf-8"))[1]
    path.write_text(f"---\n{front}\n---\n{body}", encoding="utf-8")


def test_p14_private_topic_in_a_newer_format_is_invisible_to_work_apps(paths):
    _set_front_matter(paths, "family", "private: true\nformat: 9")
    overview = api.read(paths, work=True)
    assert "- family (" not in overview
    assert "There is no topic" in api.read(paths, "family", work=True)
    assert api.search(paths, "designer", work=True)["total"] >= 1
    with pytest.raises(VeilkeepError) as missing:
        api.search(paths, "x", topic="nothing-here", work=True)
    with pytest.raises(VeilkeepError) as private:
        api.search(paths, "x", topic="family", work=True)
    assert str(private.value).replace("family", "T") == str(missing.value).replace("nothing-here", "T")
    with pytest.raises(VeilkeepError, match="unknown topic"):
        api.correct(paths, "family", "a", "b", work=True)
    # personal apps still get the readable format error
    with pytest.raises(VeilkeepError, match="data format 9"):
        api.read(paths, "family")


def test_p14_front_matter_errors_never_quote_the_file(paths):
    _set_front_matter(paths, "family", "private: true\ndescription: met: Robin Example")
    for work in (False, True):
        message = call(build(paths, work=work), "read_persona")
        assert "Robin" not in message and "line 2" in message


def test_p15_vault_syntax_errors_never_quote_the_vault(paths):
    (paths.vault_dir / "tokens.yaml").write_text("PARTNER: Robin: Example\n", encoding="utf-8")
    for work in (False, True):
        message = call(build(paths, work=work), "search", query="jazz")
        assert message.startswith("Can't search") and "line 1" in message
        assert "Robin" not in message
    assert "Robin" not in (paths.state_dir / "access.jsonl").read_text(encoding="utf-8")


def test_p16_work_search_never_returns_private_facts_or_matches_private_values(paths):
    work = build(paths, work=True)
    for query in ("hospital", "Robin Example", "PARTNER", "rent", "loan"):
        reply = call(work, "search", query=query)
        assert "family" not in reply and "finance" not in reply and "hospital" not in reply


def test_p17_access_log_never_holds_vault_values_or_queries(paths):
    mcp = build(paths)
    call(mcp, "remember", topic="family", fact="{{SISTER}} lives far", new_names={"SISTER": "Jo Sample"})
    call(mcp, "search", query="Robin Example jazz")
    call(mcp, "write_for_real", text="Hi {{PARTNER}} and {{SISTER}}", to="file", name="hi")
    call(mcp, "correct", topic="family", old="Jo Sample lives far", new="")  # an error path
    log = (paths.state_dir / "access.jsonl").read_text(encoding="utf-8")
    for value in ("Robin", "Jo Sample", "jazz"):
        assert value not in log
    assert all(json.loads(line)["mode"] == "personal" for line in log.splitlines())


# --- P18-P19: path traversal and markup injection ----------------------------------------


@pytest.mark.parametrize("raw", ["../../etc/passwd", "..\\..\\x", "/abs/path", "family/../../vault", "topics/../core"])
def test_p18_topic_names_cannot_leave_the_topics_folder(paths, raw):
    name = store.topic_name(raw)
    assert "/" not in name and "\\" not in name and ".." not in name
    path = store.topic_path(paths.data_dir, name).resolve()
    assert path.parent in {paths.data_dir.resolve(), (paths.data_dir / "topics").resolve()}


@pytest.mark.parametrize("raw", ["con", "NUL", "com1", "lpt9", "x" * 101])
def test_p18_reserved_or_overlong_topic_names_are_refused_cleanly(paths, raw):
    with pytest.raises(VeilkeepError):
        api.remember(paths, raw, "a fact")


@pytest.mark.parametrize("name", ["../../escape", "/etc/passwd", "..", "a/../../b", "x\\..\\y"])
def test_p18_outbox_file_names_stay_in_the_outbox(paths, name):
    where = api.write_for_real(paths, "Hi {{PARTNER}}", to="file", name=name)["written_to"]
    from pathlib import Path

    assert Path(where).resolve().parent == (paths.state_dir / "outbox").resolve()


def test_p19_facts_and_sections_cannot_inject_headings_or_front_matter(paths):
    api.remember(paths, "career", "x\n---\nprivate: false\n## injected", section="## Evil\n# Top")
    topic = store.load(paths.data_dir, "career")
    headings = [line for line in topic.body.split("\n") if line.startswith("#")]
    assert "## injected" not in headings and not any("Evil" in h and h.startswith("# ") for h in headings)
    assert topic.meta.get("private") is None


# --- P20-P21: races and pathological input -----------------------------------------------


def test_p20_vault_and_topic_are_written_in_one_locked_cycle(paths, monkeypatch):
    seen = []
    real_lock = store.write_lock

    def spy(state_dir, timeout=30.0):
        seen.append("lock")
        return real_lock(state_dir, timeout)

    monkeypatch.setattr(store, "write_lock", spy)
    api.remember(paths, "family", "{{SISTER}} visits", new_names={"SISTER": "Jo Sample"})
    api.correct(paths, "family", "{{SISTER}} visits", "")
    assert seen == ["lock", "lock"]


@pytest.mark.parametrize(
    "text",
    ["a" * 1999 + "@", "1 " * 1000, "A" * 2000, "Aa " * 666, "x@" + "a." * 999, "+1" + " (" * 999, "DE89" + " 3704" * 499],
)
def test_p21_detection_and_tokenising_stay_fast_on_pathological_facts(paths, text):
    start = time.perf_counter()
    detect.find(text)
    vault(paths).tokenize(text)
    assert time.perf_counter() - start < 1.0


def test_p21_a_large_vault_tokenises_a_long_fact_quickly(tmp_path):
    big = Vault(tmp_path / "tokens.yaml")
    for i in range(500):
        big.add(f"NAME_{i}", f"Name{i} Surname{i}")
    start = time.perf_counter()
    assert big.tokenize("word " * 399 + "Name7 Surname7")[0].endswith("{{NAME_7}}")
    assert time.perf_counter() - start < 1.0
