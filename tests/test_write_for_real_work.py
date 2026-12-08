import asyncio
import hashlib
import json
import sys
import time

import pytest

from veilkeep import api, clipclear, server


def call(mcp, tool, **kwargs):
    result = asyncio.run(mcp.call_tool(tool, kwargs))
    return "\n".join(block.text for block in result.content)


def build(paths, work):
    overrides = {"data_dir": str(paths.data_dir), "vault_dir": str(paths.vault_dir), "state_dir": str(paths.state_dir)}
    return server.build(work=work, overrides=overrides)


def last_log(paths):
    return json.loads((paths.state_dir / "access.jsonl").read_text(encoding="utf-8").splitlines()[-1])


def test_work_mode_refuses_private_tokens(paths):
    message = call(build(paths, True), "write_for_real", text="Dear {{PARTNER}}", to="file", name="x")
    assert message.startswith("Not written:") and "PARTNER" in message
    assert "Robin" not in message
    assert not (paths.state_dir / "outbox" / "x.txt").exists()
    record = last_log(paths)
    assert record["tool"] == "write_for_real" and record["mode"] == "work" and "PARTNER" in record["error"]


def test_work_mode_answers_the_same_for_private_and_missing_tokens(paths):
    with pytest.raises(api.VeilkeepError) as private:
        api.write_for_real(paths, "{{PARTNER}}", "file", "a", work=True)
    with pytest.raises(api.VeilkeepError) as missing:
        api.write_for_real(paths, "{{NOT_IN_VAULT}}", "file", "b", work=True)
    assert str(private.value).replace("PARTNER", "X") == str(missing.value).replace("NOT_IN_VAULT", "X")


def test_personal_mode_still_fills_private_tokens(paths):
    message = call(build(paths, False), "write_for_real", text="Hi {{PARTNER}}", to="file", name="p")
    assert "Not written" not in message
    assert (paths.state_dir / "outbox" / "p.txt").read_text(encoding="utf-8") == "Hi Robin Example"


def test_work_mode_fills_tokens_marked_work_in_the_vault(paths):
    vault_file = paths.vault_file
    vault_file.write_text(vault_file.read_text(encoding="utf-8") + "OFFICE_CITY: {value: Springfield, work: true}\n", encoding="utf-8")
    result = api.write_for_real(paths, "Meet in {{OFFICE_CITY}}", "file", "w", work=True)
    assert result["filled"] == ["OFFICE_CITY"]
    assert (paths.state_dir / "outbox" / "w.txt").read_text(encoding="utf-8") == "Meet in Springfield"
    with pytest.raises(api.VeilkeepError):  # a private token in the same text still blocks it
        api.write_for_real(paths, "{{OFFICE_CITY}} {{PARTNER}}", "file", "w2", work=True)


def test_log_records_size_and_destination(paths):
    call(build(paths, False), "write_for_real", text="Hi {{PARTNER}}", to="file", name="log")
    record = last_log(paths)
    assert record["chars"] == len("Hi Robin Example")
    assert record["destination"].endswith("log.txt")
    assert "Robin" not in json.dumps(record)


def _fake_clipboard(tmp_path):
    store_file = tmp_path / "clip.txt"
    copy = [sys.executable, "-c", f"import sys,pathlib;pathlib.Path({str(store_file)!r}).write_bytes(sys.stdin.buffer.read())"]
    paste = [sys.executable, "-c", f"import sys,pathlib;sys.stdout.buffer.write(pathlib.Path({str(store_file)!r}).read_bytes())"]
    return store_file, copy, paste


def test_clipboard_cleared_when_unchanged(tmp_path):
    clip, copy, paste = _fake_clipboard(tmp_path)
    clip.write_text("secret value", encoding="utf-8")
    digest = hashlib.sha256(b"secret value").hexdigest()
    start = time.monotonic()
    assert clipclear.run(0, copy, paste, digest) is True
    assert clip.read_bytes() == b"" and time.monotonic() - start < 30


def test_clipboard_kept_when_user_copied_something_else(tmp_path):
    clip, copy, paste = _fake_clipboard(tmp_path)
    clip.write_text("something the user copied", encoding="utf-8")
    assert clipclear.run(0, copy, paste, hashlib.sha256(b"secret value").hexdigest()) is False
    assert clip.read_text(encoding="utf-8") == "something the user copied"


def test_clipboard_clear_is_scheduled_without_passing_the_text(paths, monkeypatch):
    launched = []
    monkeypatch.setattr(api.shutil, "which", lambda name: "/bin/" + name)
    monkeypatch.setattr(api.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(api.subprocess, "Popen", lambda cmd, **k: launched.append(cmd))
    monkeypatch.setenv(api.ENV_CLIPBOARD_CLEAR, "5")
    result = api.write_for_real(paths, "Hi {{PARTNER}}", "clipboard")
    assert "cleared after 5 seconds" in result["written_to"]
    assert launched and "Robin" not in " ".join(launched[0])
    assert launched[0][3] == "5" and launched[0][-1] == hashlib.sha256(b"Hi Robin Example").hexdigest()


def test_clear_can_be_disabled(paths, monkeypatch):
    launched = []
    monkeypatch.setattr(api.shutil, "which", lambda name: "/bin/" + name)
    monkeypatch.setattr(api.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(api.subprocess, "Popen", lambda cmd, **k: launched.append(cmd))
    monkeypatch.setenv(api.ENV_CLIPBOARD_CLEAR, "0")
    assert api.write_for_real(paths, "Hi {{PARTNER}}", "clipboard")["written_to"] == "your clipboard"
    assert launched == []
