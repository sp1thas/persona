"""`veilkeep disconnect`, `doctor` and `--version`, all against a temp home."""

from __future__ import annotations

import json
import os
import subprocess

import pytest

from veilkeep import __version__, check, cli, connect, doctor


def run(capsys, *argv):
    try:
        cli.main(list(argv))
        code = 0
    except SystemExit as exc:
        code = exc.code or 0
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.fixture
def apps(tmp_path, monkeypatch):
    paths = connect.app_paths(home=tmp_path / "home", environ={})
    for app, path in paths.items():
        monkeypatch.setitem(connect.APPS, app, path)
    monkeypatch.setattr(connect.shutil, "which", lambda name: None)  # no `claude` CLI unless a test adds it
    return paths


# --- disconnect ---------------------------------------------------------------------------


def test_disconnect_removes_only_veilkeep_and_keeps_a_backup(apps):
    path = apps["vscode"]
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"servers": {"other": {"command": "x"}}, "theme": "dark"}), encoding="utf-8")
    connect.connect("vscode")
    connected = path.read_text(encoding="utf-8")
    message = connect.disconnect("vscode")
    assert message.startswith("Removed veilkeep from") and "mcp.json.bak" in message
    assert json.loads(path.read_text(encoding="utf-8")) == {"servers": {"other": {"command": "x"}}, "theme": "dark"}
    assert path.with_name("mcp.json.bak").read_text(encoding="utf-8") == connected
    assert "nothing to do" in connect.disconnect("vscode")


def test_disconnect_removes_the_pre_rename_entry_only_when_ours(apps):
    path = apps["cursor"]
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"mcpServers": {"persona": {"command": "/x/persona-mcp"}}}), encoding="utf-8")
    assert "Removed persona" in connect.disconnect("cursor")
    assert json.loads(path.read_text(encoding="utf-8"))["mcpServers"] == {}
    path.write_text(json.dumps({"mcpServers": {"persona": {"command": "/x/someone-elses"}}}), encoding="utf-8")
    assert "nothing to do" in connect.disconnect("cursor")
    assert "persona" in json.loads(path.read_text(encoding="utf-8"))["mcpServers"]


def test_disconnect_dry_run_and_missing_file(apps):
    assert "nothing to do" in connect.disconnect("gemini")  # no file at all
    connect.connect("gemini")
    before = apps["gemini"].read_text(encoding="utf-8")
    assert connect.disconnect("gemini", dry_run=True).startswith("Would remove veilkeep")
    assert apps["gemini"].read_text(encoding="utf-8") == before


def test_disconnect_codex_keeps_other_tables(apps):
    path = apps["codex"]
    path.parent.mkdir(parents=True)
    path.write_text(
        'model = "x"\n\n[mcp_servers.other]\ncommand = "o"\n\n[mcp_servers.persona]\ncommand = "/old/persona-mcp"\n\n'
        '[mcp_servers.veilkeep]\ncommand = "/old/veilkeep-mcp"\nargs = []\n\n[tools]\nweb = true\n',
        encoding="utf-8",
    )
    assert "Removed veilkeep, persona" in connect.disconnect("codex")
    text = path.read_text(encoding="utf-8")
    assert "veilkeep" not in text and "persona" not in text
    assert '[mcp_servers.other]\ncommand = "o"' in text and "[tools]\nweb = true" in text
    assert path.with_name("config.toml.bak").exists()


def test_disconnect_claude_code(monkeypatch, apps):
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        if args[2] == "get":
            ok = args[3] == "veilkeep" or registered_legacy["yes"]
            return subprocess.CompletedProcess(args, 0 if ok else 1, f"{args[3]}:\n  Command: /x/{args[3]}-mcp\n", "")
        return subprocess.CompletedProcess(args, 0, "", "")

    registered_legacy = {"yes": False}
    monkeypatch.setattr(connect.shutil, "which", lambda name: "/usr/bin/claude")
    monkeypatch.setattr(connect.subprocess, "run", fake_run)
    assert connect.disconnect("claude-code") == "Removed veilkeep from Claude Code."
    assert ["claude", "mcp", "remove", "veilkeep", "-s", "user"] in calls
    registered_legacy["yes"] = True
    assert "veilkeep, persona" in connect.disconnect("claude-code")


def test_disconnect_all_and_cli(capsys, apps):
    connect.connect("cursor")
    apps["zed"].parent.mkdir(parents=True)
    code, out, _ = run(capsys, "disconnect", "--all")
    assert code == 0 and "cursor: Removed veilkeep" in out and "zed: Veilkeep isn't registered" in out
    assert "Skipped (not installed): claude-code" in out
    assert run(capsys, "disconnect")[0] == 1


# --- doctor ------------------------------------------------------------------------------


def statuses(findings, prefix):
    return [f.status for f in findings if f.label.startswith(prefix)]


def test_doctor_on_a_healthy_install(paths, apps, monkeypatch):
    monkeypatch.setattr(doctor, "_runnable", lambda command: True)
    connect.connect("cursor", work=True)
    findings = doctor.doctor({"data_dir": str(paths.data_dir), "vault_dir": str(paths.vault_dir),
                              "state_dir": str(paths.state_dir)})
    assert not [f for f in findings if f.status == doctor.FAIL], doctor.format_report(findings)
    cursor = next(f for f in findings if f.label == "app cursor")
    assert cursor.status == doctor.OK and "work mode" in cursor.detail
    assert statuses(findings, "app windsurf") == [doctor.SKIP]
    assert "No problems found." in doctor.format_report(findings)


def test_doctor_reports_a_fix_for_every_problem(paths, apps, monkeypatch, tmp_path):
    monkeypatch.setattr(doctor, "_runnable", lambda command: "missing" not in command)
    # A registered command that no longer exists, an unregistered app, an unreadable config.
    apps["cursor"].parent.mkdir(parents=True)
    apps["cursor"].write_text(json.dumps({"mcpServers": {"veilkeep": {"command": "/gone/missing-mcp"}}}), encoding="utf-8")
    apps["zed"].parent.mkdir(parents=True)
    apps["gemini"].parent.mkdir(parents=True)
    apps["gemini"].write_text("{ broken", encoding="utf-8")
    if check.POSIX_PERMISSIONS:
        os.chmod(paths.vault_file, 0o644)
    findings = doctor.doctor({"data_dir": str(paths.data_dir), "vault_dir": str(paths.vault_dir),
                              "state_dir": str(paths.state_dir)})
    assert statuses(findings, "app cursor") == [doctor.FAIL]
    assert statuses(findings, "app zed") == [doctor.WARN]
    assert statuses(findings, "app gemini") == [doctor.FAIL]
    if check.POSIX_PERMISSIONS:
        assert any(f.status == doctor.FAIL and f.fix.startswith("chmod 600") for f in findings)
    for f in findings:
        if f.status in (doctor.FAIL, doctor.WARN):
            assert f.fix, f
    report = doctor.format_report(findings)
    assert "fix: veilkeep connect cursor" in report and "problem(s) found." in report


def test_doctor_without_config_and_a_missing_binary(apps, monkeypatch):
    monkeypatch.setattr(doctor, "_runnable", lambda command: False)
    findings = doctor.doctor({})
    folders = next(f for f in findings if f.label == "folders")
    assert folders.status == doctor.FAIL and folders.fix == "run `veilkeep init`"
    assert statuses(findings, "server") == [doctor.FAIL]
    assert statuses(findings, "work server") == [doctor.FAIL]


def test_doctor_on_windows_says_what_it_cannot_verify(paths, apps, monkeypatch):
    monkeypatch.setattr(check, "POSIX_PERMISSIONS", False)
    monkeypatch.setenv("USERPROFILE", str(paths.vault_dir.parent / "elsewhere"))
    findings = doctor.doctor({"data_dir": str(paths.data_dir), "vault_dir": str(paths.vault_dir),
                              "state_dir": str(paths.state_dir)})
    assert any(f.label == "permissions" and f.status == doctor.SKIP and "not verified" in f.detail for f in findings)
    assert any(f.label == "vault location" and f.status == doctor.WARN for f in findings)


def test_runnable(tmp_path, monkeypatch):
    exe = tmp_path / "tool"
    exe.write_text("", encoding="utf-8")
    assert doctor._runnable(str(exe))
    assert not doctor._runnable(str(tmp_path / "missing"))
    monkeypatch.setattr(doctor.shutil, "which", lambda name: "/bin/" + name if name == "uvx" else None)
    assert doctor._runnable("uvx") and not doctor._runnable("nope")


def test_registration_reads_claude_code(monkeypatch, apps):
    monkeypatch.setattr(connect.shutil, "which", lambda name: "/usr/bin/claude")
    out = "veilkeep:\n  Scope: User config\n  Type: stdio\n  Command: /opt/bin/uvx\n  Args: --from veilkeep veilkeep-mcp\n"
    monkeypatch.setattr(connect.subprocess, "run", lambda args, **kw: subprocess.CompletedProcess(args, 0, out, ""))
    assert connect.registration("claude-code") == ["/opt/bin/uvx", "--from", "veilkeep", "veilkeep-mcp"]


def test_doctor_cli_exit_code(capsys, apps, monkeypatch):
    monkeypatch.setattr(doctor, "_runnable", lambda command: True)
    code, out, _ = run(capsys, "doctor")
    assert code == 1 and "fix: run `veilkeep init`" in out


def test_version(capsys):
    code, out, _ = run(capsys, "--version")
    assert code == 0 and out.strip() == f"veilkeep {__version__}"
