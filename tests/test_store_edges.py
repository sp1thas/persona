"""Topic-file edge cases: empty sections, nested headings, CRLF, duplicates, replace/remove."""

from __future__ import annotations

import pytest

from veilkeep import store


def test_add_to_a_new_section_creates_it():
    body = store.add_fact("# Family\n", "Partner", "{{PARTNER}} likes tea")
    assert body == "# Family\n\n## Partner\n\n- {{PARTNER}} likes tea\n"


def test_add_to_an_empty_section_keeps_a_blank_line_after_the_heading():
    body = store.add_fact("# T\n\n## A\n\n## B\n\n- b1\n", "A", "a1")
    assert "## A\n\n- a1\n\n## B" in body


def test_add_appends_after_the_last_bullet_and_before_the_next_heading():
    body = store.add_fact("# T\n\n## A\n\n- a1\n\n## B\n\n- b1\n", "A", "a2")
    assert body.index("- a2") < body.index("## B") and body.index("- a1") < body.index("- a2")


def test_section_names_match_case_insensitively():
    body = store.add_fact("# T\n\n## Partner\n\n- p1\n", "partner", "p2")
    assert body.count("## Partner") == 1 and "- p2" in body


def test_nested_headings_end_a_section():
    body = "# T\n\n## A\n\n- a1\n\n### Sub\n\n- s1\n"
    # "### Sub" is part of section A (only ## and # end it), so the new bullet goes after s1.
    assert store.add_fact(body, "A", "a2").rstrip().endswith("- a2")


def test_exact_duplicate_is_refused():
    with pytest.raises(store.VeilkeepError, match="already saved"):
        store.add_fact("# T\n\n## A\n\n- a1\n", "A", "a1")


def test_empty_body_gets_a_section():
    assert store.add_fact("", "Facts", "x") == "\n## Facts\n\n- x\n".lstrip("\n")


def test_replace_and_remove():
    body = "# T\n\n## A\n\n- one\n- two\n"
    assert "- 2\n" in store.replace_fact(body, "two", "2")
    assert "two" not in store.replace_fact(body, "two", "")


def test_replace_tolerates_crlf_and_spacing():
    body = "# T\r\n\r\n## A\r\n\r\n- one  two\r\n"
    assert "- 1 2" in store.replace_fact(body, "one two", "1 2")


def test_replace_suggests_the_closest_line():
    with pytest.raises(store.VeilkeepError, match="Did you mean 'likes green tea'"):
        store.replace_fact("# T\n\n- likes green tea\n", "likes green tee", "x")


def test_replace_without_a_close_match_says_to_read_the_topic():
    with pytest.raises(store.VeilkeepError, match="Read the topic"):
        store.replace_fact("# T\n\n- alpha\n", "zzzzzzzz", "x")


def test_replace_refuses_ambiguous_lines():
    with pytest.raises(store.VeilkeepError, match="more than once"):
        store.replace_fact("# T\n\n- same\n\n## B\n\n- same\n", "same", "x")


def test_parse_handles_bom_and_missing_front_matter():
    meta, body = store.parse("﻿---\ndescription: d\nprivate: true\n---\n# T\n")
    assert meta == {"description": "d", "private": True} and body.startswith("# T")
    assert store.parse("# Just a body\n")[0] == {}


def test_topic_and_section_name_cleaning():
    assert store.topic_name("My Family!") == "my-family"
    assert store.clean_section("## Care\nand more") == "Care and more"
    assert store.topic_name("../etc/passwd/..") == "etc-passwd"  # no path can survive
    with pytest.raises(store.VeilkeepError):
        store.topic_name("!!!")
