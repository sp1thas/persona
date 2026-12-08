import pytest

from veilkeep import config


def test_no_data_dir_is_an_error():
    with pytest.raises(config.ConfigError, match="No data dir configured"):
        config.resolve()


def test_precedence_args_over_env_over_file(tmp_path, monkeypatch):
    for name in ("from_file", "from_env", "from_arg"):
        (tmp_path / name).mkdir()
    config.write_config(config.config_path(), data_dir=tmp_path / "from_file")
    assert config.resolve().data_dir == tmp_path / "from_file"

    monkeypatch.setenv(config.ENV_DATA, str(tmp_path / "from_env"))
    assert config.resolve().data_dir == tmp_path / "from_env"

    assert config.resolve(data_dir=str(tmp_path / "from_arg")).data_dir == tmp_path / "from_arg"


def test_rejects_data_inside_git_repo(tmp_path):
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    (tmp_path / "repo" / "data").mkdir()
    with pytest.raises(config.ConfigError, match="inside a git repository"):
        config.resolve(data_dir=str(tmp_path / "repo" / "data"))


def test_rejects_data_inside_code_repo():
    assert config.REPO_ROOT is not None  # the tests run from the repo (an editable install)
    with pytest.raises(config.ConfigError):
        config.resolve(data_dir=str(config.REPO_ROOT / "examples" / "data"))


def test_source_checkout_only_for_a_repo_layout(tmp_path):
    repo = tmp_path / "repo"
    (repo / "src" / "veilkeep").mkdir(parents=True)
    (repo / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    assert config.source_checkout(repo / "src" / "veilkeep" / "config.py") == repo.resolve()
    # An installed wheel: site-packages/veilkeep/config.py, no src/ and no pyproject.toml.
    wheel = tmp_path / "venv" / "lib" / "python3.13" / "site-packages" / "veilkeep" / "config.py"
    assert config.source_checkout(wheel) is None
    # A src/ layout without the project file is not a checkout either.
    (repo / "pyproject.toml").unlink()
    assert config.source_checkout(repo / "src" / "veilkeep" / "config.py") is None


def test_installed_wheel_skips_the_code_repo_check(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "REPO_ROOT", None)
    (tmp_path / "data").mkdir()
    assert config.resolve(data_dir=str(tmp_path / "data")).data_dir == tmp_path / "data"


def test_rejects_nested_vault(tmp_path):
    (tmp_path / "data" / "vault").mkdir(parents=True)
    with pytest.raises(config.ConfigError, match="separate folders"):
        config.resolve(data_dir=str(tmp_path / "data"), vault_dir=str(tmp_path / "data" / "vault"))


def test_syncthing_detection(tmp_path):
    (tmp_path / "Sync" / ".stfolder").mkdir(parents=True)
    (tmp_path / "Sync" / "persona").mkdir()
    assert config.in_syncthing(tmp_path / "Sync" / "persona")
    assert not config.in_syncthing(tmp_path)
