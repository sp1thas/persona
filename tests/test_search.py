"""search: ranked snippets, paging, size caps, work mode; size caps and summaries in read."""

from __future__ import annotations

import asyncio
import json

import pytest

from veilkeep import api, server, store
from veilkeep.store import VeilkeepError


def call(mcp, tool, **kwargs):
    result = asyncio.run(mcp.call_tool(tool, kwargs))
    return "\n".join(block.text for block in result.content)


def build(paths, work=False):
    overrides = {"data_dir": str(paths.data_dir), "vault_dir": str(paths.vault_dir), "state_dir": str(paths.state_dir)}
    return server.build(work=work, overrides=overrides)


def facts(result):
    return [r["fact"] for r in result["results"]]


def test_finds_and_ranks_whole_words_first(paths):
    api.remember(paths, "career", "Learning to play the piano")
    api.remember(paths, "career", "Prefers piano music while working on prototypes")
    result = api.search(paths, "piano proto")
    assert result["total"] == 3  # the two piano facts and "front-end prototyping" (prefix of a word)
    assert facts(result)[0] == "Prefers piano music while working on prototypes"  # matches both words
    assert result["results"][0]["topic"] == "career" and result["results"][0]["section"] == "Notes"
    assert facts(result)[-1] == "Figma, user research, front-end prototyping"


def test_matching_ignores_case_and_accents(paths):
    api.remember(paths, "career", "Café meetings on Fridays")
    assert facts(api.search(paths, "CAFE"))[0] == "Café meetings on Fridays"
    api.remember(paths, "career", "Μαθήματα κιθάρας")
    assert facts(api.search(paths, "μαθηματα"))[0] == "Μαθήματα κιθάρας"


def test_real_names_in_the_query_match_their_tokens_in_personal_mode(paths):
    result = api.search(paths, "Robin Example")
    assert result["total"] >= 1
    assert all("Robin" not in f for f in facts(result))
    assert any("{{PARTNER}}" in f for f in facts(result))


def test_no_match_and_empty_query(paths):
    assert api.search(paths, "zzzzqqq")["total"] == 0
    with pytest.raises(VeilkeepError, match="empty query"):
        api.search(paths, "  ?! ")
    with pytest.raises(VeilkeepError, match="too long"):
        api.search(paths, "x" * (api.MAX_QUERY + 1))
    with pytest.raises(VeilkeepError, match="limit"):
        api.search(paths, "rent", limit=0)


def test_paging_with_limit_and_offset(paths):
    for i in range(7):
        api.remember(paths, "hobbies", f"Garden note number {i}")
    first = api.search(paths, "garden", limit=3)
    assert first["total"] == 7 and len(first["results"]) == 3 and first["next_offset"] == 3
    second = api.search(paths, "garden", limit=3, offset=3)
    last = api.search(paths, "garden", limit=3, offset=6)
    assert len(last["results"]) == 1 and last["next_offset"] is None
    seen = facts(first) + facts(second) + facts(last)
    assert sorted(seen) == sorted(f"Garden note number {i}" for i in range(7))
    assert api.search(paths, "garden", limit=999)["results"].__len__() == 7  # capped at MAX_SEARCH_LIMIT, not refused


def test_output_is_capped(paths, monkeypatch):
    for i in range(20):
        api.remember(paths, "hobbies", f"Garden {i} " + "word " * 200, keep=[])
    result = api.search(paths, "garden", limit=50)
    assert all(len(f) <= api.MAX_SNIPPET + 2 for f in facts(result))  # snippets, with "…" marks
    assert sum(len(f) for f in facts(result)) <= api.MAX_SEARCH_CHARS
    assert len(result["results"]) < 20 and result["next_offset"] == len(result["results"])


def test_snippet_is_centred_on_the_match(paths):
    api.remember(paths, "hobbies", "word " * 150 + "needle " + "word " * 150)
    snippet = facts(api.search(paths, "needle"))[0]
    assert "needle" in snippet and snippet.startswith("…") and snippet.endswith("…")


def test_topic_filter(paths):
    assert {r["topic"] for r in api.search(paths, "partner", topic="finance")["results"]} == {"finance"}


def test_work_mode_never_searches_private_topics(paths):
    personal = api.search(paths, "rent salaries partner")
    assert "finance" in {r["topic"] for r in personal["results"]}
    work = api.search(paths, "rent salaries partner", work=True)
    assert all(not store.load(paths.data_dir, r["topic"]).private for r in work["results"])
    with pytest.raises(VeilkeepError) as private:
        api.search(paths, "rent", topic="finance", work=True)
    with pytest.raises(VeilkeepError) as missing:
        api.search(paths, "rent", topic="no-such-topic", work=True)
    assert str(private.value) == str(missing.value).replace("no-such-topic", "finance")


def test_work_mode_does_not_match_private_values_through_tokens(paths):
    # "Robin Example" is the private PARTNER value: a work app must not learn that it is a token.
    assert api.search(paths, "Robin Example", work=True)["total"] == 0


def test_server_search_logs_without_the_query(paths):
    mcp = build(paths)
    out = call(mcp, "search", query="Robin Example rent")
    assert "match(es)" in out and "Robin" not in out
    record = json.loads((paths.state_dir / "access.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert record["tool"] == "search" and record["mode"] == "personal" and record["total"] >= 1
    assert "Robin" not in json.dumps(record) and "rent" not in json.dumps(record).lower().replace("returned", "")
    assert "finance" in record["topics"]


def test_server_search_paging_hint_and_errors(paths):
    for i in range(4):
        api.remember(paths, "hobbies", f"Garden note number {i}")
    mcp = build(paths)
    assert "offset=2" in call(mcp, "search", query="garden", limit=2)
    assert call(mcp, "search", query="garden", offset=10) == "No more matches."
    assert call(mcp, "search", query="zzzzqqq").startswith("No saved fact matches")
    assert call(mcp, "search", query="").startswith("Can't search:")
    log = (paths.state_dir / "access.jsonl").read_text(encoding="utf-8")
    assert "garden" not in log.lower()


# --- read_persona caps and summaries ----------------------------------------------------


def test_huge_topic_is_truncated_with_a_note(paths, monkeypatch):
    monkeypatch.setattr(api, "MAX_READ_CHARS", 400)
    for i in range(30):
        api.remember(paths, "hobbies", f"Garden note number {i}")
    text = api.read(paths, "hobbies")
    assert len(text) < 700
    assert "[Truncated: 'hobbies'" in text and "search(query=..., topic='hobbies')" in text
    assert "30 facts" in text
    assert api.read(paths, "career").startswith("# Career") and "Truncated" not in api.read(paths, "career")


def test_overview_summaries_use_description_or_sections(paths):
    api.remember(paths, "hobbies", "Garden note", section="Outdoors")
    overview = api.read(paths)
    assert "- career (2 facts): Work life." in overview
    assert "- hobbies (1 facts): sections: Outdoors" in overview
    assert "search(query=...)" in overview


def test_overview_summary_is_capped(paths):
    topic = store.load(paths.data_dir, "career")
    topic.meta["description"] = "long " * 100
    store.save(topic)
    line = next(line for line in api.read(paths).splitlines() if line.startswith("- career"))
    assert line.endswith("…") and len(line) < api.MAX_SUMMARY_CHARS + 40
