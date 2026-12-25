"""Preview the parent's "Today's play" card without playing a session.

    python tools/art/card_preview.py --out work/card                  every demo session, as PNGs
    python tools/art/card_preview.py --out work/card typical --film   plus its entrance, frame by frame
    python tools/art/card_preview.py --show marathon                  play it in a window, as on exit

The demo sessions are synthetic and seeded, so two runs give the same pictures.
They exist only for looking at the card: the app never reads them.
"""

import argparse
import os
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILM_TIMES = (0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.3)
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


class _Key:
    """The two fields of a mapper ``Action`` that ``PlayStats`` reads."""

    kind = "letter"

    def __init__(self, letter):
        self.letter = letter


def _session(seed, sittings, letters, favourite=None, bias=0.3, parties_after=(), extra_animals=()):
    """``sittings`` is a list of (seconds, mean gap between presses); a long silence follows each."""
    from lilypad.effects.animals import ANIMAL_LETTERS
    from lilypad.stats import PlayStats

    rng = random.Random(seed)
    stats = PlayStats()
    pool = [(letter, animal) for letter, animal in ANIMAL_LETTERS.items() if letter in letters]
    t = 0.0
    for index, (length, pace) in enumerate(sittings):
        end = t + length
        while t < end:
            letter, animal = rng.choice(pool)
            stats.on_action(_Key(letter), t)
            stats.on_animal(favourite if favourite and rng.random() < bias else animal, t)
            t += min(55.0, max(0.4, rng.expovariate(1.0 / pace)))
        if index in parties_after:
            stats.on_party(t)
            for step in range(1, 151):              # a 150 s track, watched to the end
                stats.party_playing(t + step)
                if step % 20 == 0:
                    stats.on_action(_Key(rng.choice(pool)[0]), t + step)
            t += 150.0
        t += 400.0 + 900.0 * rng.random()           # she wandered off
    for name in extra_animals:
        stats.on_animal(name, t - 1300.0)
    return stats


def sessions():
    """Six sessions that between them reach every state the card has."""
    from lilypad.stats import PlayStats

    return {
        # half an hour in five sittings, two parties, 17 letters, a clear favourite
        "typical": _session(5, [(420, 4), (300, 6), (530, 3), (180, 9), (240, 5)], ALPHABET[:17],
                            favourite="giraffe", bias=0.35, parties_after=(0, 2)),
        # the parent exits straight away
        "zero": PlayStats(),
        # forty seconds of poking at three keys
        "first_minute": _session(9, [(40, 5)], "AMZ"),
        # everything found, over an hour, a long name as favourite, more animals than letters
        "full": _session(11, [(900, 3), (700, 4), (1100, 3), (600, 5), (640, 4)], ALPHABET,
                         favourite="xrayfish", bias=0.25, parties_after=(0, 1, 2, 3, 4),
                         extra_animals=("stegosaurus", "triceratops", "pterodactyl", "brachiosaurus")),
        # one sitting pair, one party
        "one_party": _session(21, [(380, 5), (310, 4)], "TRXBCDGLO", favourite="trex",
                              bias=0.4, parties_after=(1,)),
        # the Pi was left on: hours of play in fifteen sittings
        "marathon": _session(33, [(800, 4)] * 4 + [(1200, 3)] * 5 + [(500, 6)] * 6, ALPHABET[:23],
                             favourite="owl", bias=0.2,
                             parties_after=(0, 2, 4, 5, 6, 8, 9, 11, 12, 13, 14)),
    }


def film(build, size, times=FILM_TIMES, columns=4, width=640):
    """The entrance as a contact sheet, each frame composed exactly as the app composes it."""
    import pygame

    from lilypad import summary

    staging = summary._Staging.prepare(build, staged=True)
    staging.open(99.0, 1 / summary.FPS)
    height = width * size[1] // size[0]
    rows = -(-len(times) // columns)
    sheet = pygame.Surface((columns * width, rows * height))
    frame = pygame.Surface(size)
    label = pygame.font.Font(None, 30)
    for index, t in enumerate(times):
        staging.draw(frame, t, 99.0)
        thumb = pygame.transform.smoothscale(frame, (width, height))
        thumb.blit(label.render(f"{t:.1f} s", True, (255, 255, 0)), (8, 6))
        sheet.blit(thumb, ((index % columns) * width, (index // columns) * height))
    return sheet


def show(stats, size, seconds, root=None):
    """Play the card in a window through the real exit-path loop. Esc or closing the window ends it."""
    import pygame

    from lilypad import summary

    screen = pygame.display.set_mode(size)
    pygame.display.set_caption("Today's play (preview)")

    def poll():
        return any(event.type == pygame.QUIT
                   or (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE)
                   for event in pygame.event.get())

    summary.run_summary(screen, stats, time.monotonic() + seconds, poll, root=root)


def _size(text):
    width, _, height = text.lower().partition("x")
    return int(width), int(height)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sessions", nargs="*", help="demo sessions to draw (default: all)")
    p.add_argument("--out", type=Path, help="folder for <session>.png (and <session>_film.png)")
    p.add_argument("--film", action="store_true", help="also write the entrance as a contact sheet")
    p.add_argument("--show", metavar="SESSION", help="play one session's card in a window")
    p.add_argument("--seconds", type=float, default=8.0, help="how long --show holds the card")
    p.add_argument("--size", type=_size, default=(1920, 1080), metavar="WxH")
    p.add_argument("--art", choices=("painted", "traced", "drawn"), default="painted")
    p.add_argument("--art-dir", type=Path, help="asset root (the folder holding painted/, album/, fonts/)")
    p.add_argument("--src", type=Path, default=ROOT / "src")
    args = p.parse_args(argv)
    if not args.out and not args.show:
        p.error("give --out FOLDER, --show SESSION, or both")

    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    if not args.show:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    sys.path.insert(0, str(args.src))
    import pygame

    from lilypad import summary
    from lilypad.effects import animal_art

    pygame.init()
    pygame.display.set_mode(args.size)
    animal_art.set_art_mode(args.art, root=args.art_dir)
    demo = sessions()
    unknown = [name for name in [*args.sessions, *([args.show] if args.show else [])] if name not in demo]
    if unknown:
        p.error(f"unknown session {unknown[0]!r}; choose from {', '.join(demo)}")

    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        for name in args.sessions or demo:
            started = time.perf_counter()
            build = summary.build_card(args.size, demo[name], args.art_dir)
            spent = (time.perf_counter() - started) * 1000
            pygame.image.save(build.final(), str(args.out / f"{name}.png"))
            if args.film:
                pygame.image.save(film(build, args.size), str(args.out / f"{name}_film.png"))
            print(f"{name:13s} {args.size[0]}x{args.size[1]}  built in {spent:4.0f} ms, {len(build.layers)} layers")
    if args.show:
        show(demo[args.show], args.size, args.seconds, args.art_dir)
    pygame.quit()


if __name__ == "__main__":
    main()
