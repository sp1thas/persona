"""Talk to the real `veilkeep-work-mcp` process over stdio, as an AI app would."""

import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PRIVATE_MARKERS = ["Robin", "Example Bank", "Springfield"]  # real values from the example vault/topics


def _text(result) -> str:
    return "\n".join(block.text for block in result.content if hasattr(block, "text"))


async def _session(paths, module="veilkeep.work"):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", module],
        env={
            "PATH": "",
            "VEILKEEP_DATA_DIR": str(paths.data_dir),
            "VEILKEEP_VAULT_DIR": str(paths.vault_dir),
            "VEILKEEP_STATE_DIR": str(paths.state_dir),
            "VEILKEEP_CONFIG": str(paths.state_dir / "none.toml"),
        },
    )
    return stdio_client(params), params


def run(paths, steps):
    async def go():
        client, _ = await _session(paths)
        async with client as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await steps(session)

    return asyncio.run(asyncio.wait_for(go(), timeout=60))


def test_private_content_is_unreachable_through_every_tool(paths):
    async def steps(session):
        out = {"tools": sorted(t.name for t in (await session.list_tools()).tools)}
        out["overview"] = _text(await session.call_tool("read_persona", {}))
        out["finance"] = _text(await session.call_tool("read_persona", {"topic": "finance"}))
        out["family"] = _text(await session.call_tool("read_persona", {"topic": "family"}))
        out["missing"] = _text(await session.call_tool("read_persona", {"topic": "no-such-topic"}))
        out["write"] = _text(await session.call_tool("write_for_real", {"text": "Hi {{PARTNER}} in {{CITY_HOME}}", "to": "file", "name": "x"}))
        out["remember"] = _text(await session.call_tool("remember", {"topic": "work-notes", "fact": "Robin Example likes jazz"}))
        out["correct"] = _text(await session.call_tool("correct", {"topic": "family", "old": "x", "new": "y"}))
        out["search"] = _text(await session.call_tool("search", {"query": "rent salaries partner Robin Example bank"}))
        out["search_private"] = _text(await session.call_tool("search", {"query": "rent", "topic": "finance"}))
        out["search_missing"] = _text(await session.call_tool("search", {"query": "rent", "topic": "no-such-topic"}))
        return out

    out = run(paths, steps)
    assert out["tools"] == ["correct", "read_persona", "remember", "search", "write_for_real"]
    # "remember" echoes the app's own text back, so it is checked separately below.
    everything = "\n".join(str(v) for k, v in out.items() if k not in {"tools", "remember"})
    for marker in PRIVATE_MARKERS:
        assert marker not in everything, marker
    assert "- finance (" not in out["overview"] and "- family (" not in out["overview"]
    assert out["finance"] == out["missing"].replace("no-such-topic", "finance")  # looks nonexistent
    assert out["correct"] == "Not changed: unknown topic 'family'"  # same as for a topic that doesn't exist
    assert out["write"].startswith("Not written")
    assert "finance" not in out["search"] and "family" not in out["search"] and "Rent" not in out["search"]
    assert out["search_private"] == out["search_missing"].replace("no-such-topic", "finance")
    assert not (paths.state_dir / "outbox" / "x.txt").exists()
    assert "{{PARTNER}}" not in out["remember"]  # a private value typed by the app isn't tokenised/acknowledged


def test_the_work_server_cannot_be_switched_to_personal_mode(paths):
    async def steps(session):
        return _text(await session.call_tool("read_persona", {"topic": "finance"}))

    # Extra flags are refused outright; there is no --personal, and --work is the only no-op alias.
    import subprocess

    bad = subprocess.run([sys.executable, "-m", "veilkeep.work", "--data-dir", "/tmp/x"], capture_output=True, text=True)
    assert bad.returncode == 2
    assert "Not available" not in run(paths, steps)  # still the work server


def test_access_log_marks_the_calls_as_work_mode(paths):
    async def steps(session):
        await session.call_tool("read_persona", {})

    run(paths, steps)
    import json

    record = json.loads((paths.state_dir / "access.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert record["mode"] == "work"
