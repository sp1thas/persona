import json
import os
from pathlib import PurePath

import pytest

from veilkeep import check, config, connect, migrate, scaffold, store
from veilkeep.vault import Vault, tokens_in

V1_MODULE = """---
module: finance
description: Household money.
covers: [rent]
sensitivity: high
updated: '2026-11-01'
---
# Finance

## Fixed costs

- Rent ~€1,150/month
- Paid to Robin Example
"""


def test_vault_tokenize_prefers_longest_and_skips_tokens(paths):
    vault = Vault(paths.vault_file)
    assert vault.tokenize("Robin Example and robin   example in {{PARTNER}}")[0] == "{{PARTNER}} and {{PARTNER}} in {{PARTNER}}"
    assert vault.leaks("Springfieldish") == []


def test_tokens_in_ignores_comments():
    assert tokens_in("<!-- e.g. {{HINT}} -->\n- {{PARTNER}} likes tea") == {"PARTNER"}


def test_check_finds_and_fixes_hand_typed_names(paths):
    family = paths.data_dir / "topics" / "family.md"
    family.write_text(family.read_text(encoding="utf-8") + "- Robin Example loves jazz\n", encoding="utf-8")
    (paths.data_dir / "topics" / "family.sync-conflict-20261101-abc.md").write_text("x", encoding="utf-8")
    result = check.check(paths)
    assert not result["ok"]
    assert any("PARTNER" in p for p in result["problems"])
    assert "family.sync-conflict-20261101-abc" not in store.topic_names(paths.data_dir)

    fixed = check.check(paths, fix=True)
    assert fixed["fixed"]
    assert "- {{PARTNER}} loves jazz" in family.read_text(encoding="utf-8")


@pytest.mark.skipif(os.name != "posix", reason="needs POSIX permission bits")
def test_check_flags_loose_vault_permissions(paths):
    paths.vault_file.chmod(0o644)
    assert any("chmod 600" in p for p in check.check(paths)["problems"])


def test_init_creates_everything_once(tmp_path):
    paths = config.Paths(tmp_path / "data", tmp_path / "vault", tmp_path / "state", tmp_path / "c.toml")
    created = scaffold.init(paths)
    assert len(store.topic_names(paths.data_dir)) == 1 + len(scaffold.topic_templates())
    if os.name == "posix":  # Windows has no POSIX permission bits
        assert (paths.vault_dir.stat().st_mode & 0o777) == 0o700
    assert scaffold.init(paths) == []
    assert created
    assert check.check(paths)["ok"]


def test_migrate_v1_layout(paths):
    data = paths.data_dir
    # Turn the example back into the old layout.
    (data / "topics").rename(data / "modules")
    (data / "modules" / "finance.md").write_text(V1_MODULE, encoding="utf-8")
    (data / "core.md").write_text("---\nmodule: core\nsensitivity: low\n---\n# Core\n\n## About me\n\n- Mid 40s\n", encoding="utf-8")
    (data / "policy.yaml").write_text("clients:\n  cursor: {modules: [core, career]}\n", encoding="utf-8")
    (data / "inbox").mkdir()
    (data / "inbox" / "laptop.md").write_text(
        "# Inbox\n\n- [3fa2c1d9] 2026-11-09T10:00:00 client=cursor module=family :: Robin Example likes tea\n"
        "- [3fa2c1da] 2026-11-09T10:01:00 client=cursor module=nope :: Prefers trains\n",
        encoding="utf-8",
    )
    (data / "changelog").mkdir()
    (data / "changelog" / "laptop.md").write_text("# Changelog\n", encoding="utf-8")
    assert migrate.needs_migration(paths)

    result = migrate.migrate(paths)

    assert result["migrated"] and result["inbox_moved_to_review"] == 2
    assert result["old_policy"] == {"cursor": ["core", "career"]}
    for gone in ("modules", "inbox", "changelog", "policy.yaml"):
        assert not (data / gone).exists()
    finance = store.load(data, "finance")
    assert finance.meta == {"description": "Household money.", "private": True}
    assert "Paid to {{PARTNER}}" in finance.facts()
    assert not store.load(data, "career").private
    assert store.load(data, "core").meta == {}
    assert store.load(data, "family").section_facts(store.TO_REVIEW) == ["{{PARTNER}} likes tea"]
    assert store.load(data, "core").section_facts(store.TO_REVIEW) == ["Prefers trains"]
    assert (paths.state_dir / "backups").exists()
    assert not migrate.needs_migration(paths)
    assert migrate.migrate(paths) == {"migrated": False}


def test_connect_json_and_codex(tmp_path, monkeypatch):
    desktop, codex = tmp_path / "desktop.json", tmp_path / "config.toml"
    desktop.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}}), encoding="utf-8")
    codex.write_text('model = "o4"\n\n[mcp_servers.persona]\ncommand = "/bin/persona-mcp"\nargs = ["--client", "codex"]\n\n[other]\nk = 1\n', encoding="utf-8")
    monkeypatch.setitem(connect.APPS, "claude-desktop", desktop)
    monkeypatch.setitem(connect.APPS, "codex", codex)

    connect.connect("claude-desktop", work=True)
    config_ = json.loads(desktop.read_text(encoding="utf-8"))
    assert config_["mcpServers"]["other"] == {"command": "x"}
    entry = config_["mcpServers"]["veilkeep"]
    assert entry["args"] == [] and PurePath(entry["command"]).stem.lower() == "veilkeep-work-mcp"  # ".EXE" on Windows
    assert (tmp_path / "desktop.json.bak").exists()

    connect.connect("codex")
    text = codex.read_text(encoding="utf-8")
    assert text.count("[mcp_servers.veilkeep]") == 1 and "[mcp_servers.persona]" not in text and "--client" not in text and "[other]" in text

    assert "Would run: claude mcp add" in connect.connect("claude-code", dry_run=True)


def test_windows_check_says_what_it_verifies(tmp_path):
    profile = tmp_path / "Users" / "alex"
    vault = profile / "veilkeep" / "vault"
    vault.mkdir(parents=True)
    notes = check.windows_vault_notes(vault, {"USERPROFILE": str(profile)})
    assert len(notes) == 1 and "file permissions are not verified" in notes[0]


def test_windows_check_flags_a_vault_outside_the_profile_or_in_onedrive(tmp_path):
    profile = tmp_path / "Users" / "alex"
    outside = tmp_path / "Shared" / "vault"
    outside.mkdir(parents=True)
    notes = check.windows_vault_notes(outside, {"USERPROFILE": str(profile)})
    assert any("outside your user profile" in n for n in notes)
    onedrive = profile / "OneDrive"
    in_cloud = onedrive / "vault"
    in_cloud.mkdir(parents=True)
    notes = check.windows_vault_notes(in_cloud, {"USERPROFILE": str(profile), "OneDriveConsumer": str(onedrive)})
    assert any("inside OneDrive" in n for n in notes) and not any("outside" in n for n in notes)


def test_check_on_windows_reports_notes_instead_of_skipping(paths, monkeypatch):
    monkeypatch.setattr(check, "POSIX_PERMISSIONS", False)
    monkeypatch.setenv("USERPROFILE", str(paths.vault_dir.parent))
    result = check.check(paths)
    assert result["ok"]  # location findings are notes, never a failure
    assert any(n.startswith("Windows: file permissions are not verified") for n in result["notes"])


def test_data_permissions_are_not_checked_on_windows(paths, monkeypatch):
    if check.POSIX_PERMISSIONS:
        os.chmod(paths.data_dir, 0o755)
    monkeypatch.setattr(check, "POSIX_PERMISSIONS", False)
    assert check.loose_data_permissions(paths) == []
    assert not [p for p in check.check(paths)["problems"] if "by other users" in p]
