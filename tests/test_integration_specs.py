"""Integration specs in docs/integrations/ name real MCP tools and parameters.

Other apps build against these names, so renaming a tool or parameter must fail here and
force the spec (and the changelog) to be updated.
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

from veilkeep import server

ROOT = Path(__file__).resolve().parents[1]
PENNYLOOM = ROOT / "docs" / "integrations" / "pennyloom.md"


def tools() -> dict[str, set[str]]:
    listed = asyncio.run(server.build().list_tools())
    return {t.name: set(t.input_schema.get("properties", {})) for t in listed}


def exposure_table(text: str) -> dict[str, str]:
    """`tool` -> "Yes"/"No" from the "What is exposed" table."""
    section = text.split("## What is exposed", 1)[1].split("\n## ", 1)[0]
    return dict(re.findall(r"^\| `(\w+)` \| (Yes|No) \|", section, re.M))


def test_pennyloom_spec_covers_every_tool_and_only_reads():
    table = exposure_table(PENNYLOOM.read_text(encoding="utf-8"))
    assert set(table) == set(tools())  # every tool is decided, none invented
    assert {name for name, allowed in table.items() if allowed == "Yes"} == {"read_persona", "search"}


def test_pennyloom_spec_parameters_exist():
    text = PENNYLOOM.read_text(encoding="utf-8")
    available = tools()
    calls = re.findall(r"`(read_persona|search)\(([\w, ]+)\)`", text)
    assert {name for name, _ in calls} == {"read_persona", "search"}
    for name, params in calls:
        assert {p.strip() for p in params.split(",")} <= available[name], (name, params)
