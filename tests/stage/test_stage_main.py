"""The real program with the shipped config and with the legacy one, and what SPEC section 2
says must stay written inside ``main()``."""

import inspect
import os
import subprocess
import sys

import pytest

from lilypad import __main__ as app

from .conftest import REPO


@pytest.mark.parametrize("config, staged", [("config.toml", True), ("config.legacy.toml", False)])
def test_the_program_smoke_runs_and_exits_cleanly(config, staged):
    env = dict(os.environ, PYTHONPATH=str(REPO / "src"),
               SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy")
    env.pop("LILYPAD_ART_DIR", None)
    run = subprocess.run(
        [sys.executable, "-m", "lilypad", "--dev", "--smoke", "5", "--config", config],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr[-3000:]
    assert "Traceback" not in run.stderr and "failed to play" not in run.stderr, run.stderr[-3000:]
    assert ("stage ready" in run.stderr) is staged, run.stderr[-3000:]


def test_the_literals_the_other_tests_read_are_inside_main():
    source = inspect.getsource(app.main)
    assert "set_art_mode(cfg.effects.animal_art," in source
    assert source.index("set_art_mode(cfg.effects.animal_art,") < source.index("prewarm(")
    assert "SLEEP_FPS if engine.asleep" in source
    assert "lighting.set_sleep(engine.asleep)" in source
    assert source.index("engine.wake(") < source.index("mapper.feed(")
