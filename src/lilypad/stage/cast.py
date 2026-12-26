"""Which key brings which friend, what the page prints, and how big each one stands."""

from __future__ import annotations

from dataclasses import dataclass

from ..effects.animals import ANIMAL_LETTERS

#: The function keys, each always the same dinosaur (classic mode picks one at random).
DINOSAUR_KEYS = {
    "F7": "stegosaurus", "F8": "triceratops", "F9": "brachiosaurus",
    "F10": "pterodactyl", "F11": "trex", "F12": "velociraptor",
}

#: The printed word: exactly what the narrator's ``animals/<name>`` clip says, in lowercase.
WORDS = {
    "alligator": "alligator", "bear": "bear", "brachiosaurus": "brachiosaurus", "cow": "cow",
    "duck": "duck", "elephant": "elephant", "fox": "fox", "giraffe": "giraffe",
    "horse": "horse", "iguana": "iguana", "jellyfish": "jellyfish", "koala": "koala",
    "lion": "lion", "monkey": "monkey", "narwhal": "narwhal", "owl": "owl", "pig": "pig",
    "pterodactyl": "pterodactyl", "quail": "quail", "rabbit": "rabbit", "sheep": "sheep",
    "stegosaurus": "stegosaurus", "trex": "t-rex", "triceratops": "triceratops",
    "unicorn": "unicorn", "velociraptor": "velociraptor", "whale": "whale",
    "xrayfish": "x-ray fish", "yak": "yak", "zebra": "zebra",
}
NUMBER_WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
NIGHT_WORD = "night night"

#: Everyone who can come up, letters first.
FRIENDS = tuple(dict.fromkeys((*ANIMAL_LETTERS.values(), *DINOSAUR_KEYS.values())))


@dataclass(frozen=True)
class Fit:
    """Canvas height, and how far below the crest the anchor (feet) sits, in screen heights."""

    height: float = 0.648
    sink: float = 0.015


DEFAULT_FIT = Fit()
FITS = {
    # The two long necks stand taller, and further down behind the bank, than everyone else.
    "giraffe": Fit(height=0.833, sink=0.12),
    "brachiosaurus": Fit(height=0.741, sink=0.05),
    # The cow's and the pig's pictures end in a straight cut (the pig's above its trotters):
    # deep enough that no grass gap shows page under it, also at the top of a peekaboo pop.
    # The cow is also a little taller, so that sinking her does not lower her face.
    "cow": Fit(height=0.68, sink=0.035),
    "pig": Fit(height=0.67, sink=0.09),
    # Fliers hover above the grass.
    "owl": Fit(sink=-0.04),
    "pterodactyl": Fit(sink=-0.04),
}
#: No friend's painted figure (its canvas margins left out) is wider than this much of the screen.
MAX_WIDTH = 0.55


#: How tall each small friend of the idle show stands in its idle picture, in screen heights: in
#: proportion to each other, none too small to see across a room, none near the size of the hero.
SMALL_HEIGHTS = {
    "giraffe": 0.32, "brachiosaurus": 0.31, "elephant": 0.27, "trex": 0.24, "horse": 0.23,
    "yak": 0.23, "bear": 0.22, "unicorn": 0.22, "zebra": 0.22, "stegosaurus": 0.21,
    "triceratops": 0.21, "lion": 0.20, "velociraptor": 0.20, "pterodactyl": 0.19, "monkey": 0.18,
    "fox": 0.17, "koala": 0.17, "owl": 0.16, "rabbit": 0.16, "iguana": 0.15, "alligator": 0.14,
    "quail": 0.14,
}
SMALL_HEIGHT = 0.18                      # of a friend with no row above

#: The same, in the party's dance line, for friends who have no ``step`` picture.
DANCE_HEIGHTS = {
    "cow": 0.23, "duck": 0.16, "jellyfish": 0.19, "narwhal": 0.17, "pig": 0.20, "sheep": 0.19,
    "whale": 0.18, "xrayfish": 0.16,
}
#: Friends whose picture ends in a straight cut that has to stay behind the grass.
CUT = frozenset({"cow", "pig"})

#: Where a ``step`` picture lies on its ``idle`` one, ``(right, down)`` as fractions of the canvas
#: height, for the steps painted as a whole new pose (the others are joined to their idle and need
#: none). Flyers are laid head on head, so that only the wings beat. Walkers and hoppers move
#: sideways only, which keeps a foot or a leap where it was painted.
STEP_SHIFT = {
    "bear": (-0.060, 0.0),
    "monkey": (-0.051, 0.0),
    "rabbit": (-0.072, 0.0),
    "trex": (-0.057, 0.0),
    "velociraptor": (-0.061, 0.0),
    "owl": (0.063, 0.311),
    "pterodactyl": (0.054, 0.231),
    "quail": (0.050, 0.114),
}


def friend_for_key(key: str) -> str | None:
    """The friend this key always brings, or None for a key that brings nobody."""
    key = key.upper()
    return DINOSAUR_KEYS.get(key) or ANIMAL_LETTERS.get(key)


def word_for(name: str) -> str:
    return WORDS.get(name, name)


def fit_for(name: str) -> Fit:
    return FITS.get(name, DEFAULT_FIT)
