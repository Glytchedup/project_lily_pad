"""How the page looks: nothing floats, no patch shows, daisies clear the words, light in steps."""

import logging
import shutil
import tomllib
from pathlib import Path

import pygame
import pytest

from lilypad.stage import cast
from lilypad.stage.art import StageArt
from lilypad.stage.daisies import OPEN_SECONDS, Daisies
from lilypad.stage.friend import PEEK_OVERSHOOT
from lilypad.stage.layout import Layout
from lilypad.stage.night import FIGURE_LEVELS
from lilypad.stage.party import SWAY

from .test_night import STEP, Room

ROOT = Path("src/lilypad/assets")
SIZES = ((1920, 1080), (1280, 720), (800, 480))
CLEAR = (253, 238, 194)
LEVELS = (1.0, 0.95, 0.9, 0.85, 0.8)


@pytest.fixture(scope="module", autouse=True)
def display():
    pygame.init()
    pygame.display.set_mode((640, 360))
    yield


@pytest.fixture(scope="module", params=SIZES, ids=lambda s: f"{s[0]}x{s[1]}")
def art(request):
    return StageArt(Layout(request.param), root=ROOT, lily=False)


# ---------------------------------------------------------------- nothing floats

@pytest.mark.parametrize("name", ["cow", "duck", "pig", "sheep"])
def test_no_bust_ends_in_a_straight_cut_above_the_bank(art, name):
    """A picture that ends in a cut shows it as a long level bottom edge. Above the bank there
    must be none: a painted outline curves."""
    lay, hero = art.layout, art.heroes[name]
    at = hero.rect_at(lay.centre_x, lay.crest() + cast.fit_for(name).sink * lay.h)
    solid = pygame.mask.from_surface(hero.image, 127)
    w, h = solid.get_size()
    low = [next((y for y in range(h - 1, -1, -1) if solid.get_at((x, y))), None) for x in range(w)]
    longest = run = 0
    for x in range(w):
        above = low[x] is not None and at.top + low[x] + 1 < lay.crest(at.left + x)
        level = above and run and abs(low[x] - low[x - run]) <= 1
        run = run + 1 if level else int(above)
        longest = max(longest, run)
    assert longest < 0.03 * lay.w


def _cut_columns(image):
    """``(column, row)`` of the lowest ink wherever it is paint and not the dark keyline, along a
    near-level stretch: the edge a picture was cut at."""
    solid = pygame.mask.from_surface(image, 127)
    w, h = solid.get_size()
    stretches, run = [], []
    for x in range(w):
        y = next((y for y in range(h - 1, -1, -1) if solid.get_at((x, y))), None)
        pale = y is not None and all(sum(image.get_at((x, at))[:3]) > 330 for at in (y, max(0, y - 2)))
        if run and not (pale and abs(y - run[-1][1]) <= 1):
            stretches.append(run)
            run = []
        if pale:
            run.append((x, y))
    stretches.append(run)
    return [at for stretch in stretches if len(stretch) >= max(6, 0.04 * w) for at in stretch]


def _foot_columns(image):
    """``(column, row)`` of the lowest ink wherever it is within two pixels of the picture's
    lowest: the bottom edge of a whole, outlined figure, which has no cut to find."""
    solid = pygame.mask.from_surface(image, 127)
    w, h = solid.get_size()
    low = [next((y for y in range(h - 1, -1, -1) if solid.get_at((x, y))), None) for x in range(w)]
    bottom = max(y for y in low if y is not None)
    return [(x, y) for x, y in enumerate(low) if y is not None and y >= bottom - 2]


@pytest.mark.parametrize("pose", ["rest", "pop"])
@pytest.mark.parametrize("name", ["cow", "duck", "pig", "sheep"])
def test_no_page_shows_under_a_cut_at_rest_or_at_the_top_of_a_pop(art, name, pose):
    """Under the cut, or under the lowest rows of the duck and the sheep, which are outlined all
    round. Against the bank as painted, its grass gaps included, at every step of the party's
    sway."""
    lay, hero = art.layout, art.heroes[name]
    cut = _cut_columns(hero.image)
    if name == "cow":                                    # her cut runs through a black patch too
        solid = pygame.mask.from_surface(hero.image, 127)
        w, h = solid.get_size()
        cut += [(x, y) for x in range(w) for y in range(h - 1, h - 4, -1)
                if solid.get_at((x, y)) and not any(solid.get_at((x, b)) for b in range(y + 1, h))]
    if name in ("duck", "sheep"):
        cut += _foot_columns(hero.image)
    floor = 0.3 if name in ("cow", "pig") else 0.08
    assert len(cut) > floor * hero.image.get_width()     # the edge under test was found
    y = lay.crest() + cast.fit_for(name).sink * lay.h - (lay.px(PEEK_OVERSHOOT) if pose == "pop" else 0)
    reach = round(SWAY * lay.h)
    shows = []
    for sway in range(-reach, reach + 1):
        at = hero.rect_at(lay.centre_x + sway, y)
        for x, low in cut:
            under = at.left + x, at.top + low + 1
            if under[1] < art.bank_top or art.bank.get_at((under[0], under[1] - art.bank_top)).a < 128:
                shows.append((sway, under))
    if name in ("duck", "sheep") and pose == "pop":
        # A whole figure has no cut to hide: like every friend with feet, the pop may lift it
        # clear of the grass, by no more than the pop itself.
        lift = lay.px(PEEK_OVERSHOOT)
        shows = [(sway, (x, y)) for sway, (x, y) in shows
                 if art.bank.get_at((x, y + lift - art.bank_top)).a < 128]
    assert not shows, (len(shows), shows[:5])


# ------------------------------------------------------------------- shut eyes

def _drawn(hero, shut):
    out = pygame.Surface(hero.image.get_size())
    out.fill(CLEAR)
    hero.draw(out, hero.ax, hero.ay, eyes_shut=shut, floor=10**6, tone=lambda s: s)
    return out


def _apart(a, b, at):
    return max(abs(p - q) for p, q in zip(a.get_at(at)[:3], b.get_at(at)[:3]))


def test_no_patch_of_a_shut_eye_has_an_edge(art):
    """At the border of every patch the shut friend is the open one, so no rectangle shows."""
    for name, hero in art.heroes.items():
        open_, shut = _drawn(hero, False), _drawn(hero, True)
        assert hero.shut, name
        for box, _ in hero.shut:
            ring = [(x, y) for x in range(box.left, box.right) for y in (box.top, box.bottom - 1)]
            ring += [(x, y) for y in range(box.top, box.bottom) for x in (box.left, box.right - 1)]
            assert max(_apart(open_, shut, at) for at in ring) <= 3, name


def _face(lids_shut):
    """A white face with two eyes, or with two lids: the white and the glint of an open eye are
    close to the face, and the blink frame's tone is a shade off everywhere."""
    face = pygame.Surface((600, 700), pygame.SRCALPHA)
    face.fill((244, 244, 244, 255) if lids_shut else (254, 254, 254, 255))
    for x in (180, 420):
        if lids_shut:
            pygame.draw.line(face, (60, 30, 40), (x - 40, 300), (x + 40, 300), 9)
        else:
            pygame.draw.circle(face, (240, 240, 240), (x, 300), 44)       # white of the eye
            pygame.draw.circle(face, (60, 30, 40), (x, 300), 44, 6)
            pygame.draw.circle(face, (60, 30, 40), (x + 10, 300), 22)
            pygame.draw.circle(face, (250, 250, 250), (x + 10, 292), 9)   # glint
            pygame.draw.line(face, (60, 30, 40), (x - 40, 280), (x - 70, 262), 3)    # a lash
    return face


def test_a_shut_eye_leaves_nothing_of_the_open_one_and_nothing_else_changes():
    art = StageArt(Layout((1920, 1080)), root=ROOT, lily=False)
    tall = round(cast.fit_for("cow").height * 1080)
    idle = pygame.transform.smoothscale(_face(False), (600, tall))
    blink = pygame.transform.smoothscale(_face(True), (600, tall))
    hero = art._fitted("cow", idle, blink, (0.5, 0.9), (0.5, 0.4))
    shut = _drawn(hero, True)
    k = tall / 700
    for x in (180, 420):
        for dx in range(-72, 47, 2):
            for dy in range(-46, 47, 2):
                at = (x + dx, round((300 + dy) * k))
                on_eye = dx * dx + dy * dy <= 43 * 43
                on_lash = -68 <= dx <= -42 and abs(dy - (-20 + 0.6 * (dx + 40))) <= 1
                if on_eye or on_lash:
                    assert _apart(shut, blink, at) <= 3, (x, dx, dy)
    for at in ((300, round(300 * k)), (180, round(450 * k)), (20, 20)):
        assert _apart(shut, idle, at) == 0, at


# ------------------------------------------------------------ daisies and words

def test_no_open_daisy_reaches_into_a_word(art):
    lay = art.layout
    words = [cast.word_for(name) for name in cast.FRIENDS]
    words += [*cast.NUMBER_WORDS, cast.NIGHT_WORD]
    daisies, page = Daisies(art), pygame.Surface(lay.size, pygame.SRCALPHA)
    for key in "QWERTYUI":
        daisies.press(key, 0.0)
    daisies.draw(page, 10 * OPEN_SECONDS, lambda s: s)
    top = page.get_bounding_rect().top
    assert {lay.daisy_colour(k, 3) for k in "QWERTYUI"} == {0, 1, 2}
    for text in words:
        sprite = art.word(text)
        ink = sprite.image.get_bounding_rect().move(sprite.rect_at(0, lay.word_baseline).topleft)
        assert top >= ink.bottom + 3, text


def test_the_daisies_stay_big_enough_and_keep_their_heads_on_the_page(art):
    lay = art.layout
    for steps in art.daisies:
        bloom = steps[-1]
        at = bloom.rect_at(0, lay.daisy_foot)
        assert bloom.image.get_height() >= round(0.075 * lay.h)
        assert lay.h - at.top >= 0.65 * at.h          # the head is the top of the picture


# ------------------------------------------------------------- the light in steps

def _figures_while(room, seconds):
    seen = []
    for _ in range(round(seconds / STEP)):
        room.run(STEP)
        seen.append(room.engine._grade.figures)
    return seen


@pytest.mark.parametrize("light", ["day", "moon"])
def test_the_figures_dim_and_brighten_a_level_at_a_time(light):
    room = Room(rest_minutes=1.0, light=light)
    room.press("C")
    room.combo()
    room.until("dusk")
    down = [1.0, *_figures_while(room, 66.0)]         # all of dusk, into goodnight
    assert room.engine.phase == "goodnight"
    room.until("night")
    room.run(30.0)
    assert room.engine.asleep
    room.run(61.0)
    room.engine.wake(room.now)                        # a new day
    up = [down[-1], *_figures_while(room, 5.0)]
    for seen, way in ((down, LEVELS), (up, LEVELS[::-1])):
        assert [v for i, v in enumerate(seen) if i == 0 or v != seen[i - 1]] == list(way)
        assert max(abs(a - b) for a, b in zip(seen, seen[1:])) <= 0.0501


# -------------------------------------------------- the small friends of the idle show

WALKERS_AND_HOPPERS_WITH_NO_HEAD_SHIFT = ("monkey", "rabbit", "trex", "velociraptor")
FLYERS = ("owl", "pterodactyl", "quail")


def _stepping():
    """The friends whose stage frames include a ``step`` picture."""
    rows = tomllib.loads((ROOT / "stage" / "manifest.toml").read_text(encoding="utf-8"))["animals"]
    return {name for name, row in rows.items() if "step" in row["frames"]}


def _bottom(image):
    return image.get_bounding_rect().bottom


def test_every_friend_with_a_step_picture_has_both_small_ones_and_nobody_else(art):
    assert art.small_names == _stepping()
    assert len(art.small_names) == 22
    for name in cast.FRIENDS:
        pictures = [art.small(name, pose) for pose in ("idle", "step")]
        if name not in art.small_names:
            assert pictures == [None, None], name
            continue
        idle, step = pictures
        assert idle.get_size() == step.get_size(), name
        ink = idle.get_bounding_rect().union(step.get_bounding_rect())
        assert ink == idle.get_rect(), name                       # trimmed: the bottom row is the feet
    assert art.small("nobody", "idle") is None and art.small("fox", "blink") is None


def test_the_small_friends_stand_in_proportion_and_stay_small(art):
    h = art.layout.h
    tall = {name: art.small(name, "idle").get_bounding_rect().h / h for name in art.small_names}
    assert min(tall.values()) >= 0.13 and max(tall.values()) <= 0.33, tall
    for long_neck in ("giraffe", "brachiosaurus"):
        assert min(tall[long_neck] / tall["rabbit"], tall[long_neck] / tall["quail"]) > 1.7
    for name, height in tall.items():                             # the hero stays the biggest thing
        assert height < 0.7 * art.heroes[name].image.get_height() / h, name


def test_a_step_keeps_a_friend_on_its_feet(art):
    """Standing, the feet are on the bottom row. A step never reaches below them, and a walker's
    step stands on the same ground; a leap may leave it."""
    near = max(2, art.layout.px(0.006))
    for name in art.small_names - set(FLYERS):
        idle, step = art.small(name, "idle"), art.small(name, "step")
        assert idle.get_height() - _bottom(idle) <= near, name
        assert _bottom(step) <= _bottom(idle) + near, name
        if name not in WALKERS_AND_HOPPERS_WITH_NO_HEAD_SHIFT:
            assert _bottom(idle) - _bottom(step) <= near, name
    assert _bottom(art.small("rabbit", "idle")) - _bottom(art.small("rabbit", "step")) > near


def _flat(image, size=None):
    out = pygame.Surface(image.get_size(), 0, 32)
    out.fill(CLEAR)
    out.blit(image, (0, 0))
    return out if size is None else pygame.transform.smoothscale(out, size)


def _alike(a, b):
    """How many pixels of two same-sized opaque pictures are close in colour."""
    return pygame.mask.from_threshold(a, (0, 0, 0), (40, 40, 40, 255), b).count()


def test_the_two_poses_are_registered_on_the_head():
    """Swapped in place, the body does not jump: a window on the eye finds itself in the step
    picture where it was. A bear's head dips as it walks, so only sideways for her; the leaping
    friends change their whole pose."""
    art = StageArt(Layout((1280, 720)), root=ROOT, lily=False)
    rows = tomllib.loads((ROOT / "stage" / "manifest.toml").read_text(encoding="utf-8"))["animals"]
    reach, half = 24, 18
    for name in sorted(art.small_names - set(WALKERS_AND_HOPPERS_WITH_NO_HEAD_SHIFT)):
        idle, step = _flat(art.small(name, "idle")), _flat(art.small(name, "step"))
        canvas = pygame.image.load(str(ROOT / "stage" / rows[name]["frames"]["idle"]))
        source = canvas.get_bounding_rect()
        ink = art.small(name, "idle").get_bounding_rect()
        eye_x, eye_y = rows[name]["eye_at"]
        at = (ink.x + (eye_x * canvas.get_width() - source.x) * ink.h / source.h,
              ink.y + (eye_y * canvas.get_height() - source.y) * ink.h / source.h)
        window = pygame.Rect(0, 0, 2 * half, 2 * half)
        window.center = round(at[0]), round(at[1])
        window = window.clip(idle.get_rect())
        eye = idle.subsurface(window)
        found = max((_alike(step.subsurface(window.move(dx, dy)), eye), -abs(dx) - abs(dy), dx, dy)
                    for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)
                    if step.get_rect().contains(window.move(dx, dy)))
        dx, dy = found[2:]
        assert abs(dx) <= 3, (name, dx, dy)
        assert abs(dy) <= (16 if name == "bear" else 3), (name, dx, dy)


def test_the_small_friends_face_the_way_their_heroes_do(art):
    for name in art.small_names:
        small = art.small(name, "idle")
        small = small.subsurface(small.get_bounding_rect())
        size = small.get_size()
        hero = art.heroes[name].image
        hero = hero.subsurface(hero.get_bounding_rect())
        ahead = _alike(_flat(small), _flat(hero, size))
        behind = _alike(_flat(small), _flat(pygame.transform.flip(hero, True, False), size))
        assert ahead > 1.15 * behind, (name, ahead, behind)


def test_the_small_pictures_keep_within_their_memory():
    art = StageArt(Layout((1920, 1080)), root=ROOT, lily=False)
    held = sum(4 * art.small(name, pose).get_width() * art.small(name, pose).get_height()
               for name in art.small_names for pose in ("idle", "step"))
    assert art.held()["small"] == held <= 14_000_000
    assert 0 < art.held()["dancers"] <= 3_000_000


def test_dimmed_copies_of_a_busy_page_are_not_made_twice():
    """Two crossers in both poses, a peeker, the companions, their pads and a row of daisies, at
    each level the night dims to: what was asked for in one frame is still held in the next."""
    art = StageArt(Layout((1920, 1080)), root=ROOT)
    crossers = sorted(art.small_names, key=lambda n: -art.small(n, "idle").get_width())[:2]
    peeker = max(art.heroes.values(), key=lambda hero: hero.image.get_width())
    page = [art.small(name, pose) for name in crossers for pose in ("idle", "step")]
    page += [peeker.image, *(patch for _, patch in peeker.shut), art.pad.image]
    page += [sprite.image for sprite in (*art.lily.values(), *art.pip.values())]
    page += [steps[-1].image for steps in art.daisies]
    for level in FIGURE_LEVELS[1:]:
        first = [art.tone(image, level) for image in page]
        assert all(a is b for a, b in zip(first, (art.tone(image, level) for image in page))), level


# ------------------------------------------------------ a small picture that cannot be had

@pytest.fixture
def kits(tmp_path):
    for name in ("stage", "painted", "fonts"):
        shutil.copytree(ROOT / name, tmp_path / name)
    return tmp_path


def _edit(kits, old, new):
    manifest = kits / "stage" / "manifest.toml"
    text = manifest.read_text(encoding="utf-8")
    assert old in text
    manifest.write_text(text.replace(old, new), encoding="utf-8")


def _missing(kits):
    (kits / "stage" / "fox" / "step.webp").unlink()


def _garbage(kits):
    (kits / "stage" / "fox" / "step.webp").write_bytes(b"not a picture")


def _empty(kits):
    size = pygame.image.load(str(kits / "stage" / "fox" / "idle.webp")).get_size()
    pygame.image.save(pygame.Surface(size, pygame.SRCALPHA), str(kits / "stage" / "fox" / "step.png"))
    _edit(kits, 'step = "fox/step.webp"', 'step = "fox/step.png"')


def _other_canvas(kits):
    _edit(kits, 'step = "fox/step.webp"', 'step = "koala/step.webp"')


def _outside(kits):
    _edit(kits, 'step = "fox/step.webp"', 'step = "../painted/fox/step.webp"')


@pytest.mark.parametrize("spoil", [_missing, _garbage, _empty, _other_canvas, _outside])
def test_a_broken_step_picture_costs_only_that_friend_its_small_one(kits, caplog, spoil):
    spoil(kits)
    with caplog.at_level(logging.WARNING, "lilypad.stage.art"):
        art = StageArt(Layout((640, 360)), root=kits, lily=False)
    assert art.small("fox", "idle") is None and art.small("fox", "step") is None
    assert art.small_names == _stepping() - {"fox"}
    assert art.heroes["fox"].image.get_width() > 0
    assert sum("No small fox" in record.getMessage() for record in caplog.records) == 1


@pytest.mark.parametrize("spoil", [lambda kits: shutil.rmtree(kits / "stage"),
                                   lambda kits: (kits / "stage" / "manifest.toml").unlink()],
                         ids=["no kit", "no manifest"])
def test_without_the_stage_kit_there_are_no_small_friends(kits, spoil):
    spoil(kits)
    art = StageArt(Layout((640, 360)), root=kits, lily=False)
    assert art.small_names == frozenset() and art.small("fox", "idle") is None
    assert art.held()["small"] == 0


@pytest.mark.parametrize("name", ["fox", "owl"])          # the owl's step is shifted as well
def test_a_kit_painted_facing_left_is_turned_to_face_right(kits, name):
    plain = StageArt(Layout((640, 360)), root=kits, lily=False)
    manifest = kits / "stage" / "manifest.toml"
    before, table, after = manifest.read_text(encoding="utf-8").partition(f"[animals.{name}]")
    assert table and "faces_left = false" in after
    manifest.write_text(before + table + after.replace("faces_left = false", "faces_left = true", 1),
                        encoding="utf-8")
    turned = StageArt(Layout((640, 360)), root=kits, lily=False)
    size = plain.small(name, "idle").get_size()
    # Mirrored as a pair: each pose, turned back, is the picture the kit gives facing right.
    assert abs(turned.small(name, "idle").get_width() - size[0]) <= 1
    for pose in ("idle", "step"):
        back = _flat(pygame.transform.flip(turned.small(name, pose), True, False), size)
        right = _flat(plain.small(name, pose))
        assert _alike(back, right) > 0.93 * size[0] * size[1], pose
        assert _alike(_flat(turned.small(name, pose), size), right) < _alike(back, right), pose


@pytest.mark.parametrize("name, stretch", [("monkey", 0.03), ("rabbit", 0.10), ("trex", 0.09),
                                           ("velociraptor", 0.03)])
def test_a_leap_does_not_throw_the_head_forward(name, stretch):
    """A leaping step is a whole new pose, painted further forward than its idle. It is pulled
    back, so that the nose moves by no more than the stretch of the leap, in picture heights."""
    art = StageArt(Layout((1920, 1080)), root=ROOT, lily=False)
    idle, step = art.small(name, "idle"), art.small(name, "step")
    moved = (step.get_bounding_rect().right - idle.get_bounding_rect().right) / idle.get_height()
    assert abs(moved) <= stretch
