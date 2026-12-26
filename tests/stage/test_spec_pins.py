"""Pins for the stage's single constants, against the spec's values written here as literals.

These run without a window: a layout is a size, a fit is a table row. Each pin is the one a
review found could change without any other test failing. The mutation that proves each one
is recorded with the change in part D's report.
"""

import pytest

from lilypad.stage import cast
from lilypad.stage.layout import Layout

W, H = 1920, 1080


@pytest.fixture
def lay():
    return Layout((W, H))


# ------------------------------------------------------------------ layout: the disc and words


def test_the_disc_is_centred_at_36_percent_of_the_height(lay):
    assert lay.disc_centre == (960, 389)


def test_the_disc_radius_is_29_percent_of_the_height(lay):
    assert lay.disc_radius == 313


def test_the_disc_edge_is_1_2_percent_of_the_height(lay):
    assert lay.disc_edge == pytest.approx(12.96)


def test_the_disc_sinks_0_12_h(lay):
    assert lay.disc_sink == 130


def test_the_word_is_20_percent_of_the_height_on_a_baseline_at_87_5_percent(lay):
    assert lay.word_size == 216
    assert lay.word_baseline == 945


def test_pip_stands_on_the_right_at_0_905_w(lay):
    assert lay.pip_at[0] == 1738
    assert lay.pip_at[1] == 1050


def test_the_pad_is_7_5_percent_high_and_its_bottom_is_98_5_percent(lay):
    assert lay.pad_height == 81
    assert lay.pad_bottom == 1064


def test_lily_sits_at_9_5_percent_of_the_width_and_30_percent_high(lay):
    assert lay.lily_at[0] == 182
    assert lay.lily_height == pytest.approx(324.0)


def test_lilys_feet_are_at_95_5_percent_of_the_height(lay):
    assert lay.lily_at[1] == 1031


def test_an_open_daisy_is_8_5_percent_of_the_height(lay):
    assert lay.daisy_height == 92


def test_the_layout_scales_with_the_screen_height_not_the_width():
    small = Layout((800, 480))
    assert small.disc_radius == round(0.29 * 480)
    assert small.word_size == round(0.20 * 480)


# ------------------------------------------------------------------ the bank's lip


def test_the_crest_ignores_a_single_grass_blade_spike(lay):
    """Samples every 10 px at 600; one column sticks up to 900. The 0.02 W median hides it."""
    samples = {x: 600.0 for x in range(0, W, 10)}
    samples[960] = 900.0
    lay.set_crest(samples)
    assert lay.crest(960) == pytest.approx(600.0)


# ------------------------------------------------------------------ friend fits


def test_the_giraffe_stands_taller_and_sinks_further(lay):
    fit = cast.fit_for("giraffe")
    assert fit.height == pytest.approx(0.833)
    assert fit.sink == pytest.approx(0.12)


def test_the_brachiosaurus_keeps_its_own_height_and_sink():
    fit = cast.fit_for("brachiosaurus")
    assert fit.height == pytest.approx(0.741)
    assert fit.sink == pytest.approx(0.05)


@pytest.mark.parametrize("name", ["owl", "pterodactyl"])
def test_the_fliers_hover_above_the_grass(name):
    assert cast.fit_for(name).sink == pytest.approx(-0.04)


def test_the_pig_is_0_67_high_and_sinks_0_09_to_hide_its_cut():
    fit = cast.fit_for("pig")
    assert fit.height == pytest.approx(0.67)
    assert fit.sink == pytest.approx(0.09)


def test_the_night_word_is_night_night():
    assert cast.NIGHT_WORD == "night night"
