import pygame
import pytest

from lilypad import summary
from lilypad.effects import animal_art
from tools.art import card_preview


@pytest.fixture
def art_mode():
    previous = animal_art._art_mode
    yield
    animal_art.set_art_mode(previous)


def test_demo_sessions_are_repeatable_and_cover_the_cards_states():
    first, second = card_preview.sessions(), card_preview.sessions()
    assert list(first) == ["typical", "zero", "first_minute", "full", "one_party", "marathon"]
    for name in first:
        a, b = first[name], second[name]
        assert (a.time_played, a.presses, a.animal_counts, a.timeline()) == \
               (b.time_played, b.presses, b.animal_counts, b.timeline())
    assert first["zero"].presses == 0 and first["zero"].favourite is None
    assert first["first_minute"].time_played < 60 and first["first_minute"].parties == 0
    assert len(first["full"].letters_found) == 26 and first["full"].favourite == "xrayfish"
    assert first["one_party"].parties == 1
    assert first["marathon"].time_played > 3 * 3600 and len(first["marathon"].timeline().breaks) >= 10
    assert first["typical"].favourite == "giraffe" and first["typical"].parties == 2


def test_writes_a_card_and_its_entrance_for_each_named_session(tmp_path, art_mode, monkeypatch):
    monkeypatch.setattr(pygame, "quit", lambda: None)        # the session's display outlives the tool
    monkeypatch.setattr(pygame.display, "set_mode", lambda size, *a, **k: pygame.display.get_surface())
    card_preview.main(["--out", str(tmp_path), "--size", "480x270", "--art", "drawn", "--film",
                       "typical", "zero"])
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "typical.png", "typical_film.png", "zero.png", "zero_film.png"]
    assert pygame.image.load(str(tmp_path / "typical.png")).get_size() == (480, 270)
    sheet = pygame.image.load(str(tmp_path / "typical_film.png"))
    assert sheet.get_size() == (4 * 640, 3 * 360)             # 12 frames, four across


def test_the_film_ends_on_the_static_card(art_mode):
    animal_art.set_art_mode("drawn")
    size = (480, 270)
    build = summary.build_card(size, card_preview.sessions()["typical"])
    sheet = card_preview.film(build, size, times=(0.0, 5.0), columns=2, width=480)
    last = sheet.subsurface(pygame.Rect(480, 30, 480, 240))   # below the time label
    final = build.final().subsurface(pygame.Rect(0, 30, 480, 240))
    assert pygame.image.tobytes(last, "RGB") == pygame.image.tobytes(final, "RGB")


def test_an_unknown_session_is_refused(tmp_path, art_mode, monkeypatch, capsys):
    monkeypatch.setattr(pygame, "quit", lambda: None)
    monkeypatch.setattr(pygame.display, "set_mode", lambda size, *a, **k: pygame.display.get_surface())
    with pytest.raises(SystemExit):
        card_preview.main(["--out", str(tmp_path), "nosuch"])
    assert "unknown session" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        card_preview.main([])                                 # nothing to do
