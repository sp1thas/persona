"""Pins the on-disk data format documented in docs/format.md and promised in docs/compatibility.md.

`tests/data/format/v<N>/` holds files exactly as Veilkeep writes format N (the vault is stored as
`vault.yaml` because the commit guard blocks any `tokens.yaml` outside `examples/`). Every
fixture must keep loading in every later version; the current one must also be written back
byte for byte. When the format changes, add a `v<N+1>` fixture and keep the old ones.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

import pytest

from veilkeep import api, check, config, migrate, store
from veilkeep.vault import TOKEN, Vault, tokens_in

REPO = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "data" / "format"
CURRENT = FIXTURES / f"v{store.FORMAT_VERSION}"
VERSIONS = sorted(int(p.name[1:]) for p in FIXTURES.glob("v*") if p.name[1:].isdigit())


def _copy(tmp_path: Path, version: int) -> config.Paths:
    src = FIXTURES / f"v{version}"
    shutil.copytree(src / "data", tmp_path / "data")
    (tmp_path / "vault").mkdir(mode=0o700)
    shutil.copyfile(src / "vault.yaml", tmp_path / "vault" / "tokens.yaml")
    os.chmod(tmp_path / "vault" / "tokens.yaml", 0o600)
    return config.resolve(
        data_dir=str(tmp_path / "data"), vault_dir=str(tmp_path / "vault"), state_dir=str(tmp_path / "state")
    )


def test_there_is_a_fixture_for_the_current_format():
    assert CURRENT.is_dir(), f"add tests/data/format/v{store.FORMAT_VERSION}/ when bumping the format"
    assert VERSIONS[-1] == store.FORMAT_VERSION


@pytest.mark.parametrize("version", VERSIONS)
def test_every_fixture_loads_after_migrate(tmp_path, version):
    paths = _copy(tmp_path, version)
    if migrate.needs_migration(paths):
        migrate.migrate(paths)
    # Fixtures are checked out 0644; permissions are covered in test_permissions.py.
    assert [p for p in check.check(paths)["problems"] if "by other users" not in p] == []
    vault = Vault(paths.vault_file)
    for topic in store.load_all(paths.data_dir):
        assert topic.facts()
        assert tokens_in(topic.body) <= set(vault.values)
    assert api.read(paths, "household").startswith("# Household")


def test_first_layout_migrates_to_the_documented_meaning(tmp_path):
    paths = _copy(tmp_path, 1)
    assert migrate.data_format(paths) == 1
    migrate.migrate(paths)
    household = store.load(paths.data_dir, "household")
    assert household.meta == {"description": "Home, money and the people in it.", "private": True}
    assert household.section_facts(store.TO_REVIEW) == ["{{PARTNER}} is learning the cello"]
    assert not store.load(paths.data_dir, "work").private
    assert not (paths.data_dir / "modules").exists()
    assert migrate.data_format(paths) == store.FORMAT_VERSION


def test_current_fixture_reads_as_documented(tmp_path):
    paths = _copy(tmp_path, store.FORMAT_VERSION)
    assert not migrate.needs_migration(paths)
    assert store.topic_names(paths.data_dir) == ["core", "hobbies", "household", "work"]

    household = store.load(paths.data_dir, "household")
    assert household.private and household.description == "Home, money and the people in it."
    assert store.FORMAT_KEY not in household.meta
    assert household.section_facts("Money") == ["Day-to-day account at {{BANK_MAIN}}", "Rent ~€1,000/month"]
    queued = store.review_items(household.body)
    assert [(i.target, i.text) for i in queued] == [
        ("", "Typed by hand, no target yet"),
        ("People", "{{PARTNER}} is learning the cello"),
    ]
    assert store.load(paths.data_dir, "hobbies").meta == {}  # no front-matter: format 2, public
    assert not store.load(paths.data_dir, "core").private

    # Placeholders inside HTML comments are hints, not uses.
    core = store.load(paths.data_dir, "core")
    assert "{{PARTNER}}" in core.body.split("-->")[0]
    assert tokens_in("<!-- {{NOBODY}} -->") == set()

    vault = Vault(paths.vault_file)
    assert vault.values == {
        "BANK_MAIN": "Example Bank",
        "CHILD_1": "Sam Example",
        "CITY_HOME": "Springfield",
        "EMPLOYER": "Acme Analytics",
        "OFFICE_CITY": "Shelbyville",
        "PARTNER": "Robin Example",
    }
    assert [n for n in vault.values if vault.work_allowed(n)] == ["EMPLOYER", "OFFICE_CITY"]
    assert set(Vault(paths.vault_file, work_only=True).values) == {"EMPLOYER", "OFFICE_CITY"}


def test_current_format_is_written_byte_for_byte(tmp_path):
    """Load and save every current-format file: the result must equal the fixture exactly."""
    paths = _copy(tmp_path, store.FORMAT_VERSION)
    for name in ("core", "household", "work"):
        store.save(store.load(paths.data_dir, name))
        expected = store.topic_path(CURRENT / "data", name).read_text(encoding="utf-8")
        assert store.topic_path(paths.data_dir, name).read_text(encoding="utf-8") == expected
    Vault(paths.vault_file).save()
    assert paths.vault_file.read_text(encoding="utf-8") == (CURRENT / "vault.yaml").read_text(encoding="utf-8")


def test_unmarked_file_gains_the_marker_on_save(tmp_path):
    paths = _copy(tmp_path, store.FORMAT_VERSION)
    store.save(store.load(paths.data_dir, "hobbies"))
    text = store.topic_path(paths.data_dir, "hobbies").read_text(encoding="utf-8")
    assert text.startswith(f"---\n{store.FORMAT_KEY}: {store.writing_format()}\n---\n# Hobbies\n")


def test_unknown_keys_are_kept(tmp_path):
    paths = _copy(tmp_path, store.FORMAT_VERSION)
    path = store.topic_path(paths.data_dir, "work")
    path.write_text(path.read_text(encoding="utf-8").replace("---\n#", "colour: blue\n---\n#", 1), encoding="utf-8")
    store.save(store.load(paths.data_dir, "work"))
    assert "colour: blue" in path.read_text(encoding="utf-8")
    vault_text = paths.vault_file.read_text(encoding="utf-8").replace("  value: Example Bank", "  value: Example Bank\n  since: '2020'")
    paths.vault_file.write_text(vault_text, encoding="utf-8")
    Vault(paths.vault_file).save()
    assert "since: '2020'" in paths.vault_file.read_text(encoding="utf-8")


def test_placeholder_grammar_matches_the_docs():
    assert TOKEN.findall("{{PARTNER}} {{CITY_2}} {{lower}} {{2X}} {{A}} { {B} }") == ["PARTNER", "CITY_2", "A"]


# --- the docs ------------------------------------------------------------------------


def test_docs_state_the_current_format():
    text = (REPO / "docs" / "format.md").read_text(encoding="utf-8")
    stated = re.search(r"The current format is \*\*(\d+)\*\*", text)
    assert stated and int(stated.group(1)) == store.FORMAT_VERSION == store.writing_format()
    assert f"| {store.FORMAT_VERSION} |" in text  # a row in the versions table


def test_compatibility_promise_is_published():
    promise = (REPO / "docs" / "compatibility.md").read_text(encoding="utf-8")
    assert promise.startswith("# Compatibility promise")
    assert "docs/compatibility.md" in (REPO / "README.md").read_text(encoding="utf-8")
    assert "slug: 'compatibility'" in (REPO / "site" / "astro.config.mjs").read_text(encoding="utf-8")
    assert "compatibility.md" in (REPO / "docs" / "format.md").read_text(encoding="utf-8")
