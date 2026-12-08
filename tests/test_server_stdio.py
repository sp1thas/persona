"""A real `python -m veilkeep.server` process spoken to over stdio, as an AI app would."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def _text(result) -> str:
    return "\n".join(block.text for block in result.content if hasattr(block, "text"))


def run(paths, steps, *args):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "veilkeep.server", *args],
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
                return await steps(session)

    return asyncio.run(asyncio.wait_for(go(), timeout=60))


def test_personal_round_trip_over_stdio(paths):
    async def steps(session):
        tools = sorted(t.name for t in (await session.list_tools()).tools)
        overview = _text(await session.call_tool("read_persona", {}))
        family = _text(await session.call_tool("read_persona", {"topic": "family"}))
        saved = _text(await session.call_tool("remember", {
            "topic": "career", "fact": "{{MENTOR}} reviews my plans", "new_names": {"MENTOR": "Quinn Sample"}}))
        again = _text(await session.call_tool("read_persona", {"topic": "career"}))
        changed = _text(await session.call_tool("correct", {
            "topic": "career", "old": "{{MENTOR}} reviews my plans", "new": "{{MENTOR}} reviews my plans monthly"}))
        written = _text(await session.call_tool("write_for_real", {
            "text": "Dear {{MENTOR}}", "to": "file", "name": "note"}))
        return tools, overview, family, saved, again, changed, written

    tools, overview, family, saved, again, changed, written = run(paths, steps)
    assert tools == ["correct", "read_persona", "remember", "search", "write_for_real"]
    assert "{{PARTNER}}" in family and "family" in overview  # personal mode sees private topics
    assert saved.startswith("Saved to career") and "{{MENTOR}} reviews my plans" in again
    assert changed.startswith("Updated in career")
    assert "Quinn" not in "\n".join([overview, family, saved, again, changed, written])  # real values stay home
    assert (paths.state_dir / "outbox" / "note.txt").read_text().strip() == "Dear Quinn Sample"
    assert "Quinn Sample" in (paths.vault_dir / "tokens.yaml").read_text()
    log = (paths.state_dir / "access.jsonl").read_text()
    assert "Quinn" not in log and log.count("\n") >= 4


def test_work_flag_hides_private_topics_over_stdio(paths):
    async def steps(session):
        return _text(await session.call_tool("read_persona", {"topic": "family"}))

    assert "{{PARTNER}}" not in run(paths, steps, "--work")


def test_server_exits_cleanly_without_config(tmp_path):
    done = subprocess.run(
        [sys.executable, "-m", "veilkeep.server"], capture_output=True, text=True, timeout=30,
        env={**os.environ, "VEILKEEP_CONFIG": str(tmp_path / "none.toml")},
    )
    assert done.returncode == 1 and done.stderr.startswith("veilkeep-mcp:")
