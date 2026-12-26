"""The film strips' scenarios, and the stage strips they add."""

import json
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from lilypad.config import load
from lilypad.stage import night
from tools.art import filmstrip

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def stage():
    return load(ROOT / "config.toml").stage


def _down(events, key):
    return [t for t, k, pressed in events if k == key and pressed]


def test_count_taps_the_digit_and_ten_is_the_zero_key():
    for n, key in ((1, "1"), (7, "7"), (10, "0")):
        events, shots = filmstrip.script_for(f"count:{n}")
        assert [k for _, k, pressed in events if pressed] == [key]
        assert max(shots) > (n - 1) * 0.8 + 4.0          # long enough to see them leave


@pytest.mark.parametrize("name", ["count:0", "count:11", "count:C", "count", "nonsense"])
def test_bad_scenario_names_are_refused(name):
    with pytest.raises(ValueError):
        filmstrip.check_scenario(name)


def test_party_meets_eight_friends_then_presses_one_more():
    events, shots = filmstrip.script_for("party")
    downs = [(t, k) for t, k, pressed in events if pressed]
    assert len({k for _, k in downs[:8]}) == 8 and downs[8][1] == "Z"
    assert all(b[0] - a[0] >= 0.5 for a, b in zip(downs, downs[1:]))      # none replaces too soon
    assert min(shots) > downs[7][0] and min(shots) < downs[8][0] < max(shots)


@pytest.mark.parametrize("name,holds", [("goodnight", 1), ("dawn", 2)])
def test_the_parent_combo_is_held_long_enough_and_is_no_palm_slap(stage, name, holds):
    events, _ = filmstrip.script_for(name, stage)
    keys = stage.goodnight_combo
    downs = [_down(events, key) for key in keys]
    assert all(len(times) == holds for times in downs)
    for hold in range(holds):
        times = [each[hold] for each in downs]
        assert all(b - a > 0.15 for a, b in zip(times, times[1:]))
        up = min(t for t, k, pressed in events if k in keys and not pressed and t > times[-1])
        assert up - times[-1] >= stage.goodnight_hold


def test_help_lists_every_scenario(capsys):
    with pytest.raises(SystemExit):
        filmstrip.main(["--help"])
    listed = capsys.readouterr().out
    for name in ("one:", "repeat:", "hold:", "pair:", "mash", "tour", "idle", "count:", "party",
                 "goodnight", "dawn", "show", "nap"):
        assert f"\n  {name}" in listed


def test_the_ladder_scenarios_shorten_the_wait_and_the_others_keep_it():
    cfg = load(ROOT / "config.toml")
    for name in ("one:C", "idle", "goodnight", "party"):
        assert filmstrip.config_for(cfg, name) is cfg
    show, nap = (filmstrip.config_for(cfg, name).stage for name in ("show", "nap"))
    assert show.attract_minutes * 60 == nap.attract_minutes * 60 == filmstrip.WARMUP
    assert show.night_minutes == 0 < nap.night_minutes < 1
    assert cfg.stage.attract_minutes > 1


def test_classic_mode_says_which_scenarios_it_cannot_film(tmp_path, capfd):
    with pytest.raises(SystemExit) as stopped:
        filmstrip.main(["--mode", "classic", "goodnight", "--out", str(tmp_path)])
    assert stopped.value.code
    assert "goodnight: stage only" in capfd.readouterr().err


def test_a_stage_strip_says_the_phase_at_each_shot(tmp_path):
    filmstrip.main(["--mode", "stage", "--size", "320x180", "goodnight", "--out", str(tmp_path)])
    report = json.loads((tmp_path / "goodnight.json").read_text(encoding="utf-8"))
    frames = report["frames"]
    phases = list(dict.fromkeys(f["stage"]["phase"] for f in frames))
    assert phases == ["day", "dusk", "goodnight", "night"]
    black = [f for f in frames if f["stage"]["phase"] == "night" and f["luma_mean"] == 0]
    assert black and frames[-1]["stage"]["friend"] and frames[-1]["luma_mean"] > 0
    assert any(c["kind"] == "say" and c["name"].startswith("night/") for c in report["cues"])
    assert (tmp_path / "goodnight.png").is_file()
    assert night.DUSK_SECONDS < frames[-1]["t"]


@pytest.fixture
def shuffle(tmp_path):
    """The shipped config, with the stage and the pond taking turns."""
    import re

    text = (ROOT / "config.toml").read_text(encoding="utf-8")
    text, n = re.subn(r'(?m)^mode\s*=\s*"\w+"', 'mode = "shuffle"', text, count=1)
    assert n == 1
    path = tmp_path / "shuffle.toml"
    path.write_text(text, encoding="utf-8")
    assert load(path).experience.mode == "shuffle"
    return path


def test_a_nap_strip_runs_down_the_ladder_and_ends_with_the_key(tmp_path, shuffle):
    """And with no ``--mode`` a config that says shuffle films the stage."""
    filmstrip.main(["--config", str(shuffle), "--size", "320x180", "nap", "--out", str(tmp_path)])
    report = json.loads((tmp_path / "nap.json").read_text(encoding="utf-8"))
    frames = report["frames"]
    assert report["mode"] == "stage" and frames[0]["stage"]["show"]
    phases = [f["stage"]["phase"] for f in frames]
    assert list(dict.fromkeys(phases)) == ["day", "dusk", "goodnight", "night"] and phases[-1] == "day"
    woken = report["presses"][0]["t"]
    before, at = (next(f for f in frames if f["t"] == pytest.approx(woken + d)) for d in (-0.02, 0.0))
    assert before["luma_mean"] == 0 < at["luma_mean"] and at["stage"]["friend"] == "cow"
    lullaby = [(c["t"], c.get("name", "")) for c in report["cues"] if c["kind"] == "lullaby"]
    assert [name for t, name in lullaby if t <= woken] == ["", "stop", "stop"]
    assert [f["name"] for f in report["friends_shown"]] == ["cow"]
