"""The "stage" experience: one key brings one friend up on a page of a board book.

``runtime`` builds it and is the only module the main loop and the tools need. ``engine``
decides what a press did; everything heard or lit follows the :class:`Cue` list it emits.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Cue:
    """One thing for the audio engine and the keyboard lights to follow.

    ==========  ==================================================================
    tap         ``key``: that key's note, very quiet
    thud        a slap: one soft low note
    hush        fade whatever is being said, and the friend's own sound
    name        ``name``: the narrator says the friend's name
    voice       ``name``: the friend's own sound
    count       ``n``: the number aloud; ``name="final"`` for the last ("Three!")
    say         ``name``: a narrator clip by id, such as ``praise/party_start``
    boing       Pip's hop
    lullaby     the sunset's music begins; ``name="stop"``: it fades out now
    ==========  ==================================================================
    """

    kind: str
    name: str = ""
    key: str = ""
    n: int = 0
    gain: float = 1.0
