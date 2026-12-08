import asyncio
import json

from veilkeep import server


def call(mcp, tool, **kwargs):
    result = asyncio.run(mcp.call_tool(tool, kwargs))
    return "\n".join(block.text for block in result.content)


def build(paths, work=False):
    overrides = {"data_dir": str(paths.data_dir), "vault_dir": str(paths.vault_dir), "state_dir": str(paths.state_dir)}
    return server.build(work=work, overrides=overrides)


def test_five_tools():
    tools = asyncio.run(server.build().list_tools())
    assert sorted(t.name for t in tools) == ["correct", "read_persona", "remember", "search", "write_for_real"]
    remember = next(t for t in tools if t.name == "remember")
    assert "new_names" in remember.description


def test_read_and_work_mode(paths):
    assert "- finance (" in call(build(paths), "read_persona")
    assert "There is no topic" in call(build(paths, work=True), "read_persona", topic="finance")


def test_remember_and_log(paths):
    message = call(build(paths), "remember", topic="family", fact="Robin Example likes jazz")
    assert message == "Saved to family › Notes: {{PARTNER}} likes jazz"
    record = json.loads((paths.state_dir / "access.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert record["tool"] == "remember" and record["mode"] == "personal"


def test_errors_come_back_as_text(paths):
    assert call(build(paths), "remember", topic="family", fact="{{NOBODY}} x").startswith("Not saved:")


def test_write_for_real_never_returns_real_values(paths):
    message = call(build(paths), "write_for_real", text="Hi {{PARTNER}}", to="file", name="greeting")
    assert "Robin" not in message
    assert (paths.state_dir / "outbox" / "greeting.txt").read_text(encoding="utf-8") == "Hi Robin Example"


def test_work_mode_enforced_for_correct_and_write_for_real_through_the_server(paths):
    work = build(paths, work=True)
    private = call(work, "correct", topic="family", old="x", new="y")
    missing = call(work, "correct", topic="no-such-topic", old="x", new="y")
    assert private == missing.replace("no-such-topic", "family")  # a private topic looks missing
    out = call(work, "write_for_real", text="Hi {{PARTNER}}", to="file", name="x")
    assert out.startswith("Not written") and "Robin" not in out
    assert not (paths.state_dir / "outbox" / "x.txt").exists()



def test_candidates_come_back_as_text_and_are_logged_without_values(paths):
    mcp = build(paths)
    out = call(mcp, "remember", topic="career", fact="Meets Casey Sample at casey@example.org")
    assert out.startswith("Not saved:") and "casey@example.org" in out
    log = (paths.state_dir / "access.jsonl").read_text()
    assert "casey@example.org" not in log and "Casey" not in log
