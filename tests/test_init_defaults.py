"""`veilkeep init` with no folders given: prompts in a terminal, defaults otherwise.

Every test runs against a temporary HOME; the real home folder is never touched.
"""

from __future__ import annotations

import io
import sys

import pytest

from veilkeep import cli, config


@pytest.fixture
def home(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))  # how Windows expands ~
    monkeypatch.setenv(config.ENV_STATE, str(tmp_path / "state"))
    return home


class FakeStdin(io.StringIO):
    def __init__(self, text: str = "", tty: bool = True):
        super().__init__(text)
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


def answers(monkeypatch, *replies: str, tty: bool = True) -> list[str]:
    """Feed replies to `input()` and record the prompts it shows."""
    prompts: list[str] = []
    queue = list(replies)

    def fake_input(prompt=""):
        prompts.append(prompt)
        if not queue:
            raise EOFError
        return queue.pop(0)

    monkeypatch.setattr(sys, "stdin", FakeStdin(tty=tty))
    monkeypatch.setattr("builtins.input", fake_input)
    return prompts


def no_prompt(monkeypatch, *, tty: bool):
    monkeypatch.setattr(sys, "stdin", FakeStdin(tty=tty))

    def fail(prompt=""):
        raise AssertionError(f"init should not prompt: {prompt!r}")

    monkeypatch.setattr("builtins.input", fail)


def run(capsys, *argv):
    try:
        cli.main(list(argv))
        code = 0
    except SystemExit as exc:
        code = exc.code or 0
    out = capsys.readouterr()
    return code, out.out, out.err


def saved_config() -> dict:
    return config.read_config(config.config_path())


def test_accepting_every_default_completes(monkeypatch, capsys, home):
    prompts = answers(monkeypatch, "", "")
    code, out, err = run(capsys, "init")
    assert code == 0, err
    assert "~/veilkeep/data" in prompts[0] and "~/veilkeep/vault" in prompts[1]
    data, vault = home / "veilkeep" / "data", home / "veilkeep" / "vault"
    assert (data / "core.md").exists() and (data / "topics" / "family.md").exists()
    assert (vault / "tokens.yaml").exists()
    cfg = saved_config()
    assert config._expand(cfg["data_dir"]) == data.resolve()
    assert config._expand(cfg["vault_dir"]) == vault.resolve()
    # Re-running is safe and does not ask again: the folders are configured now.
    no_prompt(monkeypatch, tty=True)
    code, out, _ = run(capsys, "init")
    assert code == 0 and "Nothing to create" in out


def test_answers_override_the_defaults(monkeypatch, capsys, home, tmp_path):
    answers(monkeypatch, str(tmp_path / "mine" / "data"), str(tmp_path / "mine" / "vault"))
    code, _, err = run(capsys, "init", "--topics", "family")
    assert code == 0, err
    assert (tmp_path / "mine" / "data" / "topics" / "family.md").exists()
    assert (tmp_path / "mine" / "vault" / "tokens.yaml").exists()
    assert not (home / "veilkeep").exists()


def test_end_of_input_takes_the_defaults(monkeypatch, capsys, home):
    answers(monkeypatch)  # Ctrl-D at both prompts
    code, _, err = run(capsys, "init")
    assert code == 0, err
    assert (home / "veilkeep" / "vault" / "tokens.yaml").exists()


def test_without_a_terminal_defaults_are_used_without_asking(monkeypatch, capsys, home):
    no_prompt(monkeypatch, tty=False)
    code, _, err = run(capsys, "init")
    assert code == 0, err
    assert (home / "veilkeep" / "data" / "core.md").exists()
    assert (home / "veilkeep" / "vault" / "tokens.yaml").exists()


@pytest.mark.parametrize("flag", ["--yes", "-y"])
def test_yes_skips_the_questions_in_a_terminal(monkeypatch, capsys, home, flag):
    no_prompt(monkeypatch, tty=True)
    code, _, err = run(capsys, "init", flag)
    assert code == 0, err
    assert (home / "veilkeep" / "data" / "core.md").exists()


def test_given_folders_are_not_asked_for(monkeypatch, capsys, home, tmp_path):
    no_prompt(monkeypatch, tty=True)
    code, _, err = run(capsys, "init", "--data-dir", str(tmp_path / "d"), "--vault-dir", str(tmp_path / "v"))
    assert code == 0, err
    assert (tmp_path / "d" / "core.md").exists() and not (home / "veilkeep").exists()


def test_validation_still_applies_to_answers(monkeypatch, capsys, home, tmp_path):
    same = str(tmp_path / "same")
    answers(monkeypatch, same, same)
    code, _, err = run(capsys, "init")
    assert code == 1 and "separate" in err
    assert not config.config_path().exists()  # nothing saved


def test_answers_inside_a_git_repo_are_refused(monkeypatch, capsys, home, tmp_path):
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    answers(monkeypatch, str(tmp_path / "repo" / "data"), "")
    code, _, err = run(capsys, "init")
    assert code == 1 and "git repository" in err
    assert not config.config_path().exists()


def test_syncthing_is_a_tip_not_a_warning(monkeypatch, capsys, home):
    no_prompt(monkeypatch, tty=False)
    code, out, _ = run(capsys, "init")
    assert code == 0
    assert "not inside a Syncthing folder" not in out
    assert out.count("Syncthing") == 1 and "Tip:" in out


def test_no_tip_when_the_folders_are_already_synced(monkeypatch, capsys, home):
    (home / "veilkeep").mkdir()
    (home / "veilkeep" / ".stfolder").mkdir()
    no_prompt(monkeypatch, tty=False)
    code, out, _ = run(capsys, "init")
    assert code == 0 and "Syncthing" not in out
