"""The `interview` MCP prompt: listed by both servers, and a flow that fills the topics."""

from __future__ import annotations

import asyncio
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from veilkeep import api, config, interview, scaffold, server, store

PRIVATE_TEMPLATES = {"family", "finance", "health"}


def prompt_text(mcp, **arguments) -> str:
    result = asyncio.run(mcp.get_prompt("interview", arguments))
    return "\n".join(m.content.text for m in result.messages)


# --- in process -----------------------------------------------------------------------


def test_interview_is_a_prompt_and_the_tools_stay_five():
    mcp = server.build()
    prompts = asyncio.run(mcp.list_prompts())
    assert [p.name for p in prompts] == ["interview"]
    assert [(a.name, a.required) for a in prompts[0].arguments] == [("topic", False)]
    assert len(asyncio.run(mcp.list_tools())) == 5


def test_personal_prompt_explains_remember_new_names_and_keep():
    text = prompt_text(server.build())
    for needed in ("remember(", "new_names", "keep=", "read_persona()", "{{PARTNER}}"):
        assert needed in text
    for name in ["core", *scaffold.topic_templates()]:
        assert f"### {name}" in text
    assert "Sections: Partner; Children" in text  # sections come from the templates


def test_work_prompt_covers_public_topics_only():
    mcp = server.build(work=True)
    text = prompt_text(mcp)
    assert "remember(" in text and "keep=" in text and "new_names is refused" in text
    assert all(f"### {name}" not in text for name in PRIVATE_TEMPLATES)
    assert "### career" in text and "### core" in text
    assert "public topics only" in asyncio.run(mcp.list_prompts())[0].description


@pytest.mark.parametrize("name", sorted(PRIVATE_TEMPLATES))
def test_work_prompt_declines_a_private_topic(name):
    text = prompt_text(server.build(work=True), topic=name)
    assert "private" in text and f"### {name}" not in text and "remember(" not in text


def test_topic_argument_narrows_the_interview():
    text = prompt_text(server.build(), topic="Family")
    assert "### family (private)" in text and "### career" not in text
    custom = prompt_text(server.build(), topic="Side Gigs")
    assert "### side-gigs" in custom and "ask open questions" in custom


def test_building_the_prompt_reads_no_personal_data(monkeypatch):
    # No data dir is configured in tests: if the prompt touched the config it would fail.
    monkeypatch.setattr(config, "resolve", lambda *a, **k: pytest.fail("prompt resolved paths"))
    assert "remember(" in prompt_text(server.build())


# --- over stdio, as an app sees it -----------------------------------------------------


def list_over_stdio(paths, module: str, *args: str):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", module, *args],
        env={
            "PATH": "",
            "VEILKEEP_DATA_DIR": str(paths.data_dir),
            "VEILKEEP_VAULT_DIR": str(paths.vault_dir),
            "VEILKEEP_STATE_DIR": str(paths.state_dir),
            "VEILKEEP_CONFIG": str(paths.state_dir / "none.toml"),
        },
    )

    async def go():
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                prompts = (await session.list_prompts()).prompts
                got = await session.get_prompt("interview", {})
                tools = (await session.list_tools()).tools
                return prompts, "\n".join(m.content.text for m in got.messages), len(tools)

    return asyncio.run(asyncio.wait_for(go(), timeout=60))


def test_personal_server_offers_the_prompt_over_stdio(paths):
    prompts, text, tools = list_over_stdio(paths, "veilkeep.server")
    assert [p.name for p in prompts] == ["interview"] and tools == 5
    assert "remember(" in text and "new_names" in text and "### family" in text


def test_work_server_offers_public_topics_over_stdio(paths):
    prompts, text, tools = list_over_stdio(paths, "veilkeep.work")
    assert [p.name for p in prompts] == ["interview"] and tools == 5
    assert "remember(" in text and all(f"### {name}" not in text for name in PRIVATE_TEMPLATES)


# --- end to end: an app following the interview on a fresh setup ------------------------

# (topic, section, what the app saves, new_names, keep). The answers are obviously fake.
ANSWERS = [
    ("core", "About me", "Late 30s, lives in a large city with {{PARTNER}}", {"PARTNER": "Avery Placeholder"}, None),
    ("core", "Communication style", "Prefers short, direct answers", None, None),
    ("family", "Partner", "{{PARTNER}} works as a nurse", None, None),
    ("family", "Children", "{{CHILD_1}} started school this year", {"CHILD_1": "Kit Placeholder"}, None),
    ("career", "Current role", "Backend developer at {{EMPLOYER}}", {"EMPLOYER": "Fictional Widgets Ltd"}, None),
    ("career", "Skills and stack", "Python and PostgreSQL", None, None),
    ("home", "Housing", "Rents a flat in {{CITY_HOME}}", {"CITY_HOME": "Exampleton"}, None),
    ("preferences", "Travel", "Likes train trips to Lisbon", None, None),
    ("finance", "Savings and goals", "Saving for a home deposit at {{BANK_MAIN}}", {"BANK_MAIN": "Placeholder Bank"}, None),
    ("health", "Fitness and diet", "Runs twice a week", None, None),
    ("media", "Storage", "Photos live on a home NAS", None, None),
]

PUBLIC = {"Python", "PostgreSQL", "Lisbon"}  # what the app judges not personal


def app_saves(paths, topic, section, fact, new_names=None, keep=None):
    """What the prompt tells the app to do: on "Not saved", keep the public candidates and retry."""
    try:
        return api.remember(paths, topic, fact, section, new_names, keep)
    except api.Unconfirmed as exc:
        values = [c.value for c in exc.candidates]
        assert all(v in PUBLIC for v in values), f"untokenised personal detail: {values}"
        return api.remember(paths, topic, fact, section, new_names, [*(keep or []), *values])


REAL_VALUES = ["Avery Placeholder", "Kit Placeholder", "Fictional Widgets Ltd", "Exampleton", "Placeholder Bank"]


@pytest.fixture
def fresh(tmp_path) -> config.Paths:
    paths = config.Paths(data_dir=tmp_path / "data", vault_dir=tmp_path / "vault",
                         state_dir=tmp_path / "state", config_file=tmp_path / "config.toml")
    scaffold.init(paths)
    return paths


def test_following_the_interview_fills_every_topic_tokenised(fresh):
    text = interview.text()
    topics = [o.name for o in interview.outlines()]
    assert all(f"### {t}" in text for t in topics)

    # An app that forgets to tokenise is refused and nothing is saved...
    with pytest.raises(api.Unconfirmed):
        api.remember(fresh, "family", "Avery Placeholder works as a nurse", "Partner")
    assert not store.load(fresh.data_dir, "family").facts()

    # ...then it follows the prompt: placeholders plus new_names, keep for public things.
    for topic, section, fact, new_names, keep in ANSWERS:
        app_saves(fresh, topic, section, fact, new_names, keep)
    # A later mention of a saved name is tokenised automatically.
    api.remember(fresh, "family", "Avery Placeholder and {{CHILD_1}} bake on Sundays", "Care and routines")

    for name in topics:
        assert store.load(fresh.data_dir, name).facts(), f"{name} is still empty"
    overview = api.read(fresh)
    assert "- family (3 facts)" in overview and "- career (2 facts)" in overview
    files = "\n".join(p.read_text(encoding="utf-8") for p in [fresh.data_dir / "core.md",
                                                              *(fresh.data_dir / "topics").glob("*.md")])
    assert "{{PARTNER}} and {{CHILD_1}} bake on Sundays" in files and "Lisbon" in files
    assert not any(value in files for value in REAL_VALUES)
    vault = (fresh.vault_dir / "tokens.yaml").read_text(encoding="utf-8")
    assert all(value in vault for value in REAL_VALUES)
