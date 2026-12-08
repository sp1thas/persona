"""#25: forget (correct with an empty new), export, the change log with undo, the review queue."""

from __future__ import annotations

import json
import os
import zipfile

import pytest

from veilkeep import api, check, cli, config, export, history, review, store
from veilkeep.store import VeilkeepError


def run(capsys, paths, *argv):
    args = [*argv, "--data-dir", str(paths.data_dir), "--vault-dir", str(paths.vault_dir), "--state-dir", str(paths.state_dir)]
    try:
        cli.main(args)
        code = 0
    except SystemExit as exc:
        code = exc.code or 0
    out = capsys.readouterr()
    return code, out.out, out.err


def text_of(paths, name):
    return store.topic_path(paths.data_dir, name).read_text(encoding="utf-8")


def enable_review(paths):
    config.write_config(paths.config_file)  # keeps nothing but what is there; then add the flag
    with paths.config_file.open("a", encoding="utf-8") as fh:
        fh.write("review_saves = true\n")


# --- forget ---------------------------------------------------------------------------


def test_forget_is_correct_with_an_empty_new(paths):
    api.remember(paths, "career", "Collects vintage keyboards")
    result = api.correct(paths, "career", "Collects vintage keyboards", "")
    assert result["new"] is None
    assert "vintage keyboards" not in text_of(paths, "career")


# --- change log and undo --------------------------------------------------------------


def test_every_change_is_logged_per_device(paths, monkeypatch):
    monkeypatch.setenv(config.ENV_DEVICE, "test-laptop")
    api.remember(paths, "career", "Collects vintage keyboards")
    api.correct(paths, "career", "Collects vintage keyboards", "Collects vintage synthesizers")
    log = (paths.state_dir / store.CHANGES_FILE)
    entries = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [e["source"] for e in entries] == ["remember", "correct"]
    assert all(e["device"] == "test-laptop" and e["topic"] == "career" for e in entries)
    assert entries[1]["before"] == entries[0]["after"]
    assert "Robin" not in log.read_text(encoding="utf-8")  # tokenised text only, as stored
    if os.name == "posix":
        assert oct(log.stat().st_mode & 0o777) == "0o600"


def test_failed_saves_are_not_logged(paths):
    with pytest.raises(VeilkeepError):
        api.remember(paths, "career", "{{NOBODY}} is new")
    assert history.entries(paths) == []


def test_undo_restores_the_previous_state_of_a_topic(paths):
    original = text_of(paths, "career")
    api.remember(paths, "career", "Collects vintage keyboards")
    after_first = text_of(paths, "career")
    api.correct(paths, "career", "Collects vintage keyboards", "Collects vintage synthesizers")

    result = history.undo(paths, "career")
    assert result["source"] == "correct" and text_of(paths, "career") == after_first
    history.undo(paths, "career")
    assert text_of(paths, "career") == original  # exactly, byte for byte
    with pytest.raises(VeilkeepError, match="nothing to undo"):
        history.undo(paths, "career")
    assert [e["source"] for e in history.entries(paths)][-2:] == ["undo", "undo"]


def test_undo_of_a_new_topic_removes_it_and_targets_the_latest_change(paths):
    api.remember(paths, "career", "Collects vintage keyboards")
    api.remember(paths, "hobbies", "Bakes sourdough")
    result = history.undo(paths)  # no topic: the most recent change of any topic
    assert result["topic"] == "hobbies" and result["removed_topic"]
    assert "hobbies" not in store.topic_names(paths.data_dir)
    assert "vintage keyboards" in text_of(paths, "career")


def test_undo_refuses_when_the_file_changed_since_unless_forced(paths):
    api.remember(paths, "career", "Collects vintage keyboards")
    path = store.topic_path(paths.data_dir, "career")
    path.write_text(path.read_text(encoding="utf-8") + "\n- typed by hand\n", encoding="utf-8")
    with pytest.raises(VeilkeepError, match="has changed since"):
        history.undo(paths, "career")
    assert "typed by hand" in text_of(paths, "career")
    history.undo(paths, "career", force=True)
    assert "typed by hand" not in text_of(paths, "career") and "vintage" not in text_of(paths, "career")
    assert "typed by hand" in history.entries(paths)[-1]["before"]  # still recoverable from the log


def test_check_fix_and_review_are_logged_and_undoable(paths):
    path = store.topic_path(paths.data_dir, "career")
    before = path.read_text(encoding="utf-8")
    path.write_text(before + "\n- Lunch with Robin Example\n", encoding="utf-8")
    hand_edited = text_of(paths, "career")
    check.check(paths, fix=True)
    assert history.entries(paths)[-1]["source"] == "check --fix"
    history.undo(paths, "career")
    assert text_of(paths, "career") == hand_edited


def test_undo_cli_list_and_undo(capsys, paths):
    api.remember(paths, "career", "Collects vintage keyboards")
    code, out, _ = run(capsys, paths, "undo", "--list")
    assert code == 0 and "career" in out and "remember" in out
    code, out, _ = run(capsys, paths, "undo", "career")
    assert code == 0 and "back to its previous version" in out
    code, _, err = run(capsys, paths, "undo")
    assert code == 1 and "nothing to undo" in err


# --- export ---------------------------------------------------------------------------


def test_export_to_a_folder_without_the_vault(paths, tmp_path):
    result = export.export(paths, tmp_path / "out")
    out = tmp_path / "out"
    assert result["topics"] == 4 and not result["vault"]
    assert (out / "core.md").read_text(encoding="utf-8") == text_of(paths, "core")
    assert (out / "topics" / "finance.md").exists()
    assert not (out / "vault").exists()
    exported = "".join(p.read_text(encoding="utf-8") for p in out.rglob("*.md"))
    assert "Robin" not in exported and "{{PARTNER}}" in exported
    if os.name == "posix":
        assert oct(out.stat().st_mode & 0o777) == "0o700"
        assert oct((out / "core.md").stat().st_mode & 0o777) == "0o600"


def test_export_to_a_zip_with_the_vault(paths, tmp_path):
    export.export(paths, tmp_path / "persona.zip", with_vault=True)
    with zipfile.ZipFile(tmp_path / "persona.zip") as archive:
        names = set(archive.namelist())
        assert {"core.md", "topics/career.md", "vault/tokens.yaml"} <= names
        assert "Robin Example" in archive.read("vault/tokens.yaml").decode()


def test_export_refuses_existing_targets_git_repos_and_data_folders(paths, tmp_path):
    (tmp_path / "taken").mkdir()
    (tmp_path / "taken" / "x").write_text("x", encoding="utf-8")
    with pytest.raises(VeilkeepError, match="already exists"):
        export.export(paths, tmp_path / "taken")
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    with pytest.raises(VeilkeepError, match="git repository"):
        export.export(paths, tmp_path / "repo" / "out")
    with pytest.raises(VeilkeepError, match="data folder"):
        export.export(paths, paths.data_dir / "out")


def test_export_cli_warns_only_with_the_vault(capsys, paths, tmp_path):
    code, out, err = run(capsys, paths, "export", str(tmp_path / "plain"))
    assert code == 0 and "vault was not included" in out and err == ""
    code, out, err = run(capsys, paths, "export", str(tmp_path / "full.zip"), "--with-vault")
    assert code == 0 and "warning:" in err and "plaintext" in err


# --- review queue ---------------------------------------------------------------------


def test_review_is_off_by_default(paths):
    result = api.remember(paths, "career", "Collects vintage keyboards", section="Hobbies")
    assert not result["pending_review"]
    assert store.load(paths.data_dir, "career").section_facts("Hobbies") == ["Collects vintage keyboards"]


def test_review_queue_holds_saves_until_accepted(paths):
    enable_review(paths)
    first = api.remember(paths, "career", "Robin Example recommended a course", section="Learning")
    api.remember(paths, "career", "Collects vintage keyboards", section="Hobbies")
    api.remember(paths, "career", "Mentors two juniors", section="Learning")
    assert first["pending_review"] and first["saved"] == "{{PARTNER}} recommended a course"  # still tokenised
    topic = store.load(paths.data_dir, "career")
    assert topic.section_facts("Learning") == [] and len(topic.section_facts(store.TO_REVIEW)) == 3
    assert "### Learning" in topic.body
    with pytest.raises(VeilkeepError, match="already waiting"):
        api.remember(paths, "career", "Collects vintage keyboards")

    queue = review.pending(paths)
    assert [(e["n"], e["section"]) for e in queue] == [(1, "Learning"), (2, "Learning"), (3, "Hobbies")]
    done = review.decide(paths, [1, 3], accept=True)
    assert [d["outcome"] for d in done] == ["accepted", "accepted"]
    review.decide(paths, None, accept=False)  # reject the rest

    topic = store.load(paths.data_dir, "career")
    assert topic.section_facts("Learning") == ["{{PARTNER}} recommended a course"]
    assert topic.section_facts("Hobbies") == ["Collects vintage keyboards"]
    assert "Mentors" not in topic.body and store.TO_REVIEW not in topic.body and "###" not in topic.body
    history.undo(paths, "career")  # undo the rejection
    assert store.load(paths.data_dir, "career").section_facts(store.TO_REVIEW) == ["Mentors two juniors"]


def test_review_handles_hand_written_items_and_bad_numbers(paths):
    path = store.topic_path(paths.data_dir, "career")
    path.write_text(path.read_text(encoding="utf-8") + "\n## To review\n\n- Typed by hand\n", encoding="utf-8")
    with pytest.raises(VeilkeepError, match="numbered 5"):
        review.decide(paths, [5], accept=True)
    review.decide(paths, [1], accept=True)
    assert store.load(paths.data_dir, "career").section_facts(store.DEFAULT_SECTION) == ["Typed by hand"]
    with pytest.raises(VeilkeepError, match="nothing is waiting"):
        review.decide(paths, None, accept=True)


def test_review_cli(capsys, paths):
    enable_review(paths)
    api.remember(paths, "career", "Collects vintage keyboards")
    code, out, _ = run(capsys, paths, "review")
    assert code == 0 and "1. career › Notes: Collects vintage keyboards" in out
    code, _, err = run(capsys, paths, "review", "accept")
    assert code == 1 and "--all" in err
    code, out, _ = run(capsys, paths, "review", "accept", "--all")
    assert code == 0 and "accepted" in out
    code, out, _ = run(capsys, paths, "review")
    assert "Nothing is waiting" in out


def test_server_says_a_save_is_queued(paths):
    import asyncio

    from veilkeep import server

    enable_review(paths)
    overrides = {"data_dir": str(paths.data_dir), "vault_dir": str(paths.vault_dir), "state_dir": str(paths.state_dir),
                 "config_file": str(paths.config_file)}
    result = asyncio.run(server.build(overrides=overrides).call_tool("remember", {"topic": "career", "fact": "Plays chess"}))
    assert result.content[0].text.startswith("Queued for the user's review")


def test_write_config_keeps_other_settings(paths):
    enable_review(paths)
    config.write_config(paths.config_file, state_dir=paths.state_dir)
    assert config.flag(paths, "review_saves") is True
