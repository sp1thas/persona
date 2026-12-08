import pytest

from veilkeep import api, check, store


def topic_text(paths, name):
    return store.topic_path(paths.data_dir, name).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "section",
    ["Notes\n# Core\n- injected", "## Evil", "# Core", "Notes\r\n\r\n## Private stuff", "**bold** `code` [x](y)", "<b>tag</b>", "a | b"],
)
def test_section_cannot_inject_headings_or_markup(paths, section):
    before = sum(1 for line in topic_text(paths, "family").splitlines() if line.startswith("#"))
    result = api.remember(paths, "family", "likes jazz", section=section)
    lines = topic_text(paths, "family").splitlines()
    after = sum(1 for line in lines if line.startswith("#"))
    assert after <= before + 1  # at most the one section that was asked for
    assert "\n" not in result["section"] and not set("#*`[]<>|") & set(result["section"])
    assert f"## {result['section']}" in lines
    assert "# Core" not in lines and "## Private stuff" not in lines


def test_blank_or_markup_only_section_falls_back_to_default(paths):
    assert api.remember(paths, "family", "likes tea", section="###").get("section") == store.DEFAULT_SECTION


def test_long_section_is_truncated(paths):
    assert len(api.remember(paths, "family", "likes rum", section="x" * 500)["section"]) <= store.MAX_SECTION


def test_oversized_fact_returns_a_clear_error(paths):
    with pytest.raises(api.VeilkeepError, match="too long"):
        api.remember(paths, "family", "x" * (api.MAX_FACT + 1))
    with pytest.raises(api.VeilkeepError, match="too long"):
        api.correct(paths, "family", "old", "y" * (api.MAX_FACT + 1))


def test_too_many_or_too_long_new_names(paths):
    many = {f"NAME_{i}": f"Value {i}" for i in range(api.MAX_NEW_NAMES + 1)}
    with pytest.raises(api.VeilkeepError, match="too many new_names"):
        api.remember(paths, "family", "note", new_names=many)
    with pytest.raises(api.VeilkeepError, match="too long"):
        api.remember(paths, "family", "note {{BIG}}", new_names={"BIG": "v" * (api.MAX_NAME_VALUE + 1)})


def test_reasonable_input_still_works(paths):
    api.remember(paths, "family", "x" * api.MAX_FACT, section="Hobbies")
    assert "## Hobbies" in topic_text(paths, "family")


def _write_description(paths, name, description):
    path = store.topic_path(paths.data_dir, name)
    topic = store.load(paths.data_dir, name)
    topic.meta["description"] = description
    path.write_text(topic.render(), encoding="utf-8")


def test_check_flags_a_real_name_in_front_matter(paths):
    _write_description(paths, "family", "Life with Robin Example")
    result = check.check(paths)
    assert not result["ok"]
    assert any("family" in p and "front-matter" in p and "PARTNER" in p for p in result["problems"])


def test_check_fix_tokenises_front_matter(paths):
    _write_description(paths, "family", "Life with Robin Example")
    result = check.check(paths, fix=True)
    assert any("family" in line for line in result["fixed"])
    assert store.load(paths.data_dir, "family").description == "Life with {{PARTNER}}"
    assert check.check(paths)["ok"]
