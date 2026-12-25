"""The dance party: the friends met so far take turns while the music plays.

A stub with its final interface: the party is marked as running (which holds off sleep) and
the page carries on as usual.

The rotation brings a friend on with ``engine.bring(name, key, now, speaks=False,
calls=False, met=False)``, which returns it: set its ``sway`` (pixels sideways) each frame and
call its ``keep(now)`` for as long as it should stay. Who has been met is ``engine.friends_met`` (oldest first). Pip and
Lily dance through ``engine.companions`` (``hop``, ``pip_pose``, ``lily_pose``), daisies open
with ``engine.daisies.press(key, now)``, and the party lines are
``engine.emit(Cue("say", "praise/party_start"))`` and ``"praise/party_end"``: the audio engine
does not say them itself in stage mode.
"""

from __future__ import annotations


class PartyShow:
    def __init__(self, engine) -> None:
        self._engine = engine
        self.active = False
        self.clock = None

    def start(self, now: float, clock) -> None:
        self.active, self.clock = True, clock

    def set_clock(self, clock) -> None:
        self.clock = clock

    def end(self, now: float) -> None:
        self.active, self.clock = False, None

    def act(self, name: str, key: str, now: float) -> bool:
        """A friend's key during the party. False: treat it as at any other time."""
        return False

    def update(self, now: float) -> None:
        """Once a frame while ``active``, before the friend is updated."""
