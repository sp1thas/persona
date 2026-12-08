"""The `veilkeep` command line, driven through `cli.main`."""

from __future__ import annotations

from veilkeep import cli


def run(capsys, *argv):
    try:
        cli.main(list(argv))
        code = 0
    except SystemExit as exc:
        code = exc.code or 0
    out = capsys.readouterr()
    return code, out.out, out.err


def test_init_creates_folders_and_is_safe_to_rerun(capsys, tmp_path):
    base = ["--config", str(tmp_path / "c.toml"), "--data-dir", str(tmp_path / "data"),
            "--vault-dir", str(tmp_path / "vault"), "--state-dir", str(tmp_path / "state")]
    code, out, _ = run(capsys, "init", *base, "--topics", "family")
    assert code == 0
    assert "Created" in out and (tmp_path / "data" / "topics" / "family.md").exists()
    assert (tmp_path / "c.toml").exists()
    code, out, _ = run(capsys, "init", *base, "--topics", "family")
    assert code == 0 and "Nothing to create" in out


def test_init_refuses_data_and_vault_in_the_same_place(capsys, tmp_path):
    code, _, err = run(capsys, "init", "--config", str(tmp_path / "c.toml"),
                       "--data-dir", str(tmp_path / "x"), "--vault-dir", str(tmp_path / "x"))
    assert code == 1 and err.startswith("error:")
    assert not (tmp_path / "c.toml").exists()  # nothing saved when validation fails


def test_check_reports_a_clean_example(capsys, paths):
    code, out, _ = run(capsys, "check", "--data-dir", str(paths.data_dir), "--vault-dir", str(paths.vault_dir),
                       "--state-dir", str(paths.state_dir))
    assert code == 0 and str(paths.data_dir) in out


def test_check_exits_1_on_a_leak_and_fix_repairs_it(capsys, paths):
    topic = paths.data_dir / "topics" / "family.md"
    topic.write_text(topic.read_text() + "\n- Robin Example visits on Sundays\n")
    opts = ["--data-dir", str(paths.data_dir), "--vault-dir", str(paths.vault_dir), "--state-dir", str(paths.state_dir)]
    code, out, _ = run(capsys, "check", *opts)
    assert code == 1 and "PARTNER" in out
    code, _, _ = run(capsys, "check", "--fix", *opts)
    assert code == 0
    assert "Robin Example" not in topic.read_text()


def test_migrate_on_current_data_is_a_no_op(capsys, paths):
    code, out, _ = run(capsys, "migrate", "--data-dir", str(paths.data_dir), "--vault-dir", str(paths.vault_dir),
                       "--state-dir", str(paths.state_dir))
    assert code == 0 and "Nothing to migrate" in out


def test_connect_dry_run(capsys):
    code, out, _ = run(capsys, "connect", "claude-code", "--dry-run")
    assert code == 0 and out.startswith("Would run:")


def test_unknown_app_and_missing_command_are_usage_errors(capsys):
    assert run(capsys, "connect", "notepad")[0] == 2
    assert run(capsys, "frobnicate")[0] == 2


def test_missing_config_is_a_readable_error(capsys, tmp_path):
    code, _, err = run(capsys, "check", "--config", str(tmp_path / "none.toml"))
    assert code == 1 and err.startswith("error:")


def test_path_options_work_before_or_after_the_command(capsys, paths):
    before = run(capsys, "--data-dir", str(paths.data_dir), "--vault-dir", str(paths.vault_dir),
                 "--state-dir", str(paths.state_dir), "check")
    after = run(capsys, "check", "--data-dir", str(paths.data_dir), "--vault-dir", str(paths.vault_dir),
                "--state-dir", str(paths.state_dir))
    assert before == after


def test_legacy_persona_command_prints_a_notice(capsys, paths):
    cli.legacy_main(["migrate", "--data-dir", str(paths.data_dir)])
    assert "now `veilkeep`" in capsys.readouterr().err


def test_connect_needs_an_app_or_all(capsys):
    code, _, err = run(capsys, "connect")
    assert code == 1 and "--all" in err
    code, _, err = run(capsys, "connect", "cursor", "--all")
    assert code == 1


def test_connect_all_reports_skipped_and_failed(capsys, tmp_path, monkeypatch):
    from veilkeep import connect

    for app, path in connect.app_paths(home=tmp_path, environ={}).items():
        monkeypatch.setitem(connect.APPS, app, path)
    monkeypatch.setattr(connect.shutil, "which", lambda name: None)
    code, out, _ = run(capsys, "connect", "--all", "--dry-run")
    assert code == 0 and "No app was connected" in out and "Skipped (not installed): claude-code" in out
    (tmp_path / ".gemini").mkdir()
    (tmp_path / ".gemini" / "settings.json").write_text("[1]", encoding="utf-8")
    (tmp_path / ".cursor").mkdir()
    code, out, err = run(capsys, "connect", "--all")
    assert code == 1 and "connected to cursor" in out and "error: gemini:" in err
