"""#27: access log rotation and the `veilkeep log` viewer."""

from __future__ import annotations

import asyncio
import json

import pytest

from veilkeep import accesslog, cli, server
from veilkeep.store import VeilkeepError


def settings(paths, **values):
    lines = [f"{k} = {v}" for k, v in values.items()]
    paths.config_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write(paths, *records):
    for record in records:
        accesslog.append(paths, record)


def rec(ts, tool="read_persona", mode="personal", **extra):
    return {"ts": ts, "mode": mode, "tool": tool, **extra}


def run(capsys, paths, *argv):
    try:
        cli.main([*argv, "--data-dir", str(paths.data_dir), "--state-dir", str(paths.state_dir)])
        code = 0
    except SystemExit as exc:
        code = exc.code or 0
    out = capsys.readouterr()
    return code, out.out, out.err


# --- rotation -----------------------------------------------------------------------------


def test_defaults(paths):
    assert accesslog.limits(paths) == (accesslog.DEFAULT_MAX_BYTES, accesslog.DEFAULT_KEEP)


def test_rotates_at_the_configured_size_and_keeps_n_files(paths):
    settings(paths, log_max_bytes=200, log_keep=2)
    for i in range(40):
        write(paths, rec(f"2026-11-09T10:{i:02d}:00", topic="career"))
    state = paths.state_dir
    assert (state / "access.jsonl").stat().st_size < 200 + 100
    assert (state / "access.jsonl.1").exists() and (state / "access.jsonl.2").exists()
    assert not (state / "access.jsonl.3").exists()
    assert [p.name for p in accesslog.files(paths)] == ["access.jsonl.2", "access.jsonl.1", "access.jsonl"]
    times = [r["ts"] for r in accesslog.records(paths)]
    assert times == sorted(times) and times[-1] == "2026-11-09T10:39:00"  # oldest first, newest kept


def test_zero_max_bytes_turns_rotation_off(paths):
    settings(paths, log_max_bytes=0)
    for i in range(50):
        write(paths, rec(f"2026-11-09T10:{i:02d}:00"))
    assert accesslog.files(paths) == [paths.state_dir / "access.jsonl"]


def test_zero_keep_drops_the_full_log(paths):
    settings(paths, log_max_bytes=100, log_keep=0)
    for i in range(10):
        write(paths, rec(f"2026-11-09T10:{i:02d}:00"))
    assert accesslog.files(paths) == [paths.state_dir / "access.jsonl"]


def test_lowering_keep_removes_extra_rotated_files(paths):
    settings(paths, log_max_bytes=100, log_keep=4)
    for i in range(30):
        write(paths, rec(f"2026-11-09T10:{i:02d}:00"))
    assert (paths.state_dir / "access.jsonl.4").exists()
    settings(paths, log_max_bytes=100, log_keep=1)
    for i in range(5):
        write(paths, rec(f"2026-11-09T11:{i:02d}:00"))
    assert sorted(p.name for p in paths.state_dir.glob("access.jsonl*")) == ["access.jsonl", "access.jsonl.1"]


def test_bad_settings_fall_back_to_defaults(paths):
    settings(paths, log_max_bytes='"lots"', log_keep="true")
    assert accesslog.limits(paths) == (accesslog.DEFAULT_MAX_BYTES, accesslog.DEFAULT_KEEP)


def test_a_failed_rename_never_loses_the_line(paths, monkeypatch):
    settings(paths, log_max_bytes=50)
    write(paths, rec("2026-11-09T10:00:00"), rec("2026-11-09T10:01:00"))

    def refuse(*_args):
        raise PermissionError("file is open in another process")  # what Windows does

    monkeypatch.setattr(accesslog.os, "replace", refuse)
    write(paths, rec("2026-11-09T10:02:00"))
    assert [r["ts"][-5:] for r in accesslog.records(paths)] == ["00:00", "01:00", "02:00"]


def test_the_server_logs_through_rotation(paths):
    settings(paths, log_max_bytes=150, log_keep=3)
    overrides = {"data_dir": str(paths.data_dir), "vault_dir": str(paths.vault_dir),
                 "state_dir": str(paths.state_dir), "config_file": str(paths.config_file)}
    mcp = server.build(overrides=overrides)
    for _ in range(6):
        asyncio.run(mcp.call_tool("read_persona", {"topic": "career"}))
    assert (paths.state_dir / "access.jsonl.1").exists()
    assert len(list(accesslog.records(paths))) >= 4


# --- viewer -------------------------------------------------------------------------------


@pytest.fixture
def history(paths):
    write(
        paths,
        rec("2026-11-08T09:00:00", "read_persona", topic=None),
        rec("2026-11-09T10:00:00", "remember", topic="career", new_names=[]),
        rec("2026-11-09T18:30:00", "search", mode="work", terms=2, total=1, topics=["career"]),
        rec("2026-11-10T08:00:00", "write_for_real", to="file", chars=12),
    )
    return paths


def test_filters_by_tool_date_and_mode(history):
    assert [r["tool"] for r in accesslog.query(history, ["remember,search"])] == ["remember", "search"]
    assert [r["tool"] for r in accesslog.query(history, ["remember", "write_for_real"])] == ["remember", "write_for_real"]
    assert [r["ts"][:10] for r in accesslog.query(history, since="2026-11-09", until="2026-11-09")] == ["2026-11-09"] * 2
    assert len(accesslog.query(history, since="2026-11-09T12:00")) == 2
    assert [r["tool"] for r in accesslog.query(history, mode="work")] == ["search"]
    assert [r["tool"] for r in accesslog.query(history, limit=1)] == ["write_for_real"]  # the most recent
    assert len(accesslog.query(history, limit=0)) == 4


def test_bad_dates_are_readable_errors(history):
    with pytest.raises(VeilkeepError, match="not a date"):
        accesslog.query(history, since="last tuesday")


def test_broken_lines_are_skipped(history):
    with (history.state_dir / "access.jsonl").open("a", encoding="utf-8") as fh:
        fh.write("{half a line\n")
    assert len(accesslog.query(history, limit=0)) == 4


def test_log_cli(capsys, history):
    code, out, _ = run(capsys, history, "log", "--tool", "search")
    assert code == 0 and "search" in out and "remember" not in out and "topics=[\"career\"]" in out
    code, out, _ = run(capsys, history, "log", "--since", "2026-11-10", "--json")
    assert [json.loads(line)["tool"] for line in out.splitlines()] == ["write_for_real"]
    code, out, _ = run(capsys, history, "log", "--tool", "nothing-like-this")
    assert code == 0 and "No matching log entries." in out
    code, _, err = run(capsys, history, "log", "--until", "soon")
    assert code == 1 and "not a date" in err


def test_log_cli_without_a_log(capsys, paths):
    code, out, _ = run(capsys, paths, "log")
    assert code == 0 and "No access log yet" in out
