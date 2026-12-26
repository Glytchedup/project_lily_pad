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


def friend_for_key(key: str) -> str | None:
    """The friend this key always brings, or None for a key that brings nobody."""
    key = key.upper()
    return DINOSAUR_KEYS.get(key) or ANIMAL_LETTERS.get(key)


def word_for(name: str) -> str:
    return WORDS.get(name, name)


def fit_for(name: str) -> Fit:
    return FITS.get(name, DEFAULT_FIT)
