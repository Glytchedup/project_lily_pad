"""The parent card's typefaces: named by role, and never fatal when missing."""

import logging
import tomllib
from pathlib import Path

import pygame
import pytest

from lilypad.effects import typeface

FONTS = Path(__file__).resolve().parents[1] / "src" / "lilypad" / "assets" / "fonts"


@pytest.fixture(autouse=True)
def fresh_cache():
    typeface.clear_cache()
    yield
    typeface.clear_cache()


def _kit(tmp_path, body, files=()):
    folder = tmp_path / "fonts"
    folder.mkdir()
    (folder / "manifest.toml").write_text(body, encoding="utf-8")
    for name in files:
        (folder / name).write_bytes((FONTS / "Fraunces-Black.ttf").read_bytes())
    return tmp_path


def test_the_bundled_kit_names_every_role_and_every_file_loads():
    found = typeface.faces()
    assert set(found) == set(typeface.ROLES)
    for role, path in found.items():
        assert path.is_file() and path.parent == FONTS
        assert typeface.font(role, 40).size("Today's play 0123456789")[0] > 0


def test_every_bundled_font_file_is_used_by_the_manifest():
    with (FONTS / "manifest.toml").open("rb") as stream:
        named = set(tomllib.load(stream)["faces"].values())
    assert named == {p.name for p in FONTS.glob("*.ttf")}


def test_roles_really_are_different_faces():
    wide = typeface.font("display", 80).size("Minutes")[0]
    narrow = typeface.font("text", 80).size("Minutes")[0]
    builtin = pygame.font.Font(None, 80).size("Minutes")[0]
    assert len({wide, narrow, builtin}) == 3


def test_the_faces_cover_the_card_copy():
    needed = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 .,:'<>-"
    for role in typeface.ROLES:
        metrics = typeface.font(role, 32).metrics(needed)
        assert all(m is not None for m in metrics), role


def test_fonts_are_cached_per_role_and_size():
    assert typeface.font("strong", 30) is typeface.font("strong", 30)
    assert typeface.font("strong", 30) is not typeface.font("strong", 31)


def test_missing_kit_falls_back_quietly(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        face = typeface.font("display", 30, root=tmp_path)
    assert face.size("x")[0] > 0 and typeface.faces(tmp_path) == {}
    assert not caplog.records


def test_unknown_role_is_the_builtin_face():
    assert typeface.font("no-such-role", 30).size("Minutes") == pygame.font.Font(None, 30).size("Minutes")


@pytest.mark.parametrize("body", [
    "schema = 2\n[faces]\ndisplay = 'a.ttf'\n",
    "schema = 1\n",
    "schema = 1\n[faces]\ndisplay = 7\n",
    "schema = 1\n[faces]\ndisplay = '../a.ttf'\n",
    "schema = 1\n[faces]\ndisplay = 'C:/a.ttf'\n",
    "schema = 1\n[faces]\ndisplay = 'a.png'\n",
    "not toml at all [[[",
])
def test_a_bad_manifest_is_logged_once_and_ignored(tmp_path, caplog, body):
    root = _kit(tmp_path, body)
    with caplog.at_level(logging.WARNING):
        assert typeface.faces(root) == {}
        assert typeface.faces(root) == {}
        assert typeface.font("display", 30, root=root).size("x")[0] > 0
    assert len(caplog.records) == 1


def test_a_named_but_missing_file_costs_only_that_role(tmp_path):
    root = _kit(tmp_path, "schema = 1\n[faces]\ndisplay = 'here.ttf'\ntext = 'gone.ttf'\n",
                files=("here.ttf",))
    assert set(typeface.faces(root)) == {"display"}
    assert typeface.font("text", 30, root=root).size("x")[0] > 0


def test_an_unreadable_font_file_falls_back_and_is_not_retried(tmp_path, caplog):
    root = _kit(tmp_path, "schema = 1\n[faces]\ndisplay = 'junk.ttf'\n")
    (root / "fonts" / "junk.ttf").write_bytes(b"this is not a font")
    with caplog.at_level(logging.WARNING):
        first = typeface.font("display", 30, root=root)
        second = typeface.font("display", 44, root=root)
    assert first.size("Minutes") == pygame.font.Font(None, 30).size("Minutes")
    assert second.size("x")[0] > 0
    assert len([r for r in caplog.records if "unusable" in r.getMessage()]) == 1


def test_fit_shrinks_until_the_text_fits():
    face = typeface.fit("display", "1 h 05 min at the pond", 300, 120)
    assert face.size("1 h 05 min at the pond")[0] <= 300
    assert typeface.fit("display", "Hi", 10_000, 120).get_height() == typeface.font("display", 120).get_height()
    tiny = typeface.fit("display", "a very long line " * 20, 50, 120, floor=14)
    assert tiny.get_height() == typeface.font("display", 14).get_height()


def test_tracking_widens_text_and_render_matches_the_measurement():
    face = typeface.font("medium", 28)
    plain = typeface.render(face, "LETTERS FOUND", (255, 255, 255))
    spaced = typeface.render(face, "LETTERS FOUND", (255, 255, 255), tracking=4)
    assert spaced.get_width() > plain.get_width()
    assert spaced.get_width() == typeface.text_width(face, "LETTERS FOUND", 4)
    assert plain.get_width() == typeface.text_width(face, "LETTERS FOUND")
    assert typeface.render(face, "A", (255, 255, 255), tracking=4).get_width() == face.size("A")[0]
    assert spaced.get_bounding_rect().width > 0


def test_the_kit_ships_in_a_built_wheel():
    """Without package-data the fonts work in an editable install and vanish on the Pi."""
    with (Path(__file__).resolve().parents[1] / "pyproject.toml").open("rb") as stream:
        data = tomllib.load(stream)["tool"]["setuptools"]["package-data"]
    patterns = data["lilypad.assets.fonts"]
    assert {"**/*.ttf", "**/*.toml", "**/*.md", "**/*.txt"} <= set(patterns)
