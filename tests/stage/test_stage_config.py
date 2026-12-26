"""SPEC sections 2 and 11: which experience a config picks, and the [stage] table."""

import pytest

from lilypad.config import load

from .conftest import REPO

DEFAULTS = {
    "light": "day",
    "attract_minutes": 5.0,
    "night_minutes": 5.0,
    "attract_calls": True,
    "lullaby": True,
    "party_dancers": 5,
    "wind_down_minutes": 0.0,
    "rest_minutes": 30.0,
    "hold_seconds": 6.5,
    "word": True,
    "goodnight_combo": ("LEFTSHIFT", "RIGHTSHIFT", "ENTER"),
    "goodnight_hold": 2.0,
}


def loaded(tmp_path, text):
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")
    return load(path)


def test_no_experience_table_means_classic(tmp_path):
    assert loaded(tmp_path, "").experience.mode == "classic"
    assert load(None).experience.mode == "classic"


@pytest.mark.parametrize("name, mode", [("config.toml", "shuffle"), ("config.legacy.toml", "classic")])
def test_the_shipped_configs_pick_their_experience(name, mode):
    assert load(REPO / name).experience.mode == mode


def test_the_legacy_profile_says_classic_in_so_many_words():
    import tomllib
    with (REPO / "config.legacy.toml").open("rb") as stream:
        assert tomllib.load(stream)["experience"]["mode"] == "classic"


@pytest.mark.parametrize("text", ["", "[stage]\n"])
def test_every_stage_key_has_its_default(tmp_path, text):
    stage = loaded(tmp_path, text).stage
    assert {key: getattr(stage, key) for key in DEFAULTS} == DEFAULTS


def test_the_shipped_stage_table_is_the_defaults():
    stage = load(REPO / "config.toml").stage
    assert {key: getattr(stage, key) for key in DEFAULTS} == DEFAULTS


@pytest.mark.parametrize("line, key, value", [
    ('light = "moon"', "light", "moon"),
    ("wind_down_minutes = 0", "wind_down_minutes", 0.0),
    ("wind_down_minutes = 2.5", "wind_down_minutes", 2.5),
    ("rest_minutes = 1", "rest_minutes", 1.0),
    ("hold_seconds = 3", "hold_seconds", 3.0),
    ("word = false", "word", False),
    ('goodnight_combo = ["LEFTCTRL", "ENTER"]', "goodnight_combo", ("LEFTCTRL", "ENTER")),
    ('goodnight_combo = [" leftctrl", "Enter "]', "goodnight_combo", ("LEFTCTRL", "ENTER")),
    ("goodnight_hold = 4", "goodnight_hold", 4.0),
])
def test_every_stage_key_parses(tmp_path, line, key, value):
    assert getattr(loaded(tmp_path, f"[stage]\n{line}\n").stage, key) == value


BAD_VALUES = [
    "wind_down_minutes = -1",
    "rest_minutes = -5",
    "hold_seconds = -6.5",
    "goodnight_hold = -2",
    'wind_down_minutes = "soon"',
    'light = "disco"',
    'goodnight_combo = "ENTER"',
    "goodnight_combo = [1, 2]",
    "goodnight_combo = 5",
    'goodnight_combo = ["LEFTSHIFT", "ENTER", ""]',
    'goodnight_combo = ["LEFTSHIFT", "ENTER", "  "]',
]


@pytest.mark.parametrize("line", BAD_VALUES)
def test_a_bad_stage_value_raises_where_the_stage_runs(tmp_path, line):
    with pytest.raises(ValueError, match="stage"):
        loaded(tmp_path, f'[experience]\nmode = "stage"\n[stage]\n{line}\n')


@pytest.mark.parametrize("experience", ['[experience]\nmode = "classic"\n', ""])
@pytest.mark.parametrize("line", BAD_VALUES)
def test_a_bad_stage_value_only_warns_where_the_stage_does_not_run(tmp_path, caplog,
                                                                   experience, line):
    cfg = loaded(tmp_path, f'{experience}[stage]\nword = false\n{line}\n')
    assert {key: getattr(cfg.stage, key) for key in DEFAULTS} == DEFAULTS
    assert [r.levelname for r in caplog.records] == ["WARNING"]


@pytest.mark.parametrize("combo", ['["enter", "ENTER"]', '["ENTER", " ENTER "]', '["ENTER"]', "[]"])
def test_the_goodnight_combo_needs_two_different_keys(tmp_path, combo):
    with pytest.raises(ValueError, match="needs 2 different keys: one is too easy to mash"):
        loaded(tmp_path, f'[experience]\nmode = "stage"\n[stage]\ngoodnight_combo = {combo}\n')
