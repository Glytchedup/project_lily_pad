"""Telling a poke from a palm slap, from the times of the key-downs alone.

The mapper's own mash detection is not used: it needs five keys and arrives after each of
them has already acted. Here the first key of a cluster acts at once, so a deliberate poke
is never late, and whatever lands on top of it is only acknowledged.
"""

from __future__ import annotations

#: Key-downs closer together than this belong to one movement of the hand.
CLUSTER_GAP = 0.15
#: The key of a cluster that proves it was a slap.
SLAP_KEYS = 3
#: After a slap, a key waits CLUSTER_GAP to show it is not the first key of another one.
SLAP_CALM = 2.0


class PressClassifier:
    """``press`` for every key-down and ``poll`` once a frame; both say what to do about it."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._last_at = float("-inf")
        self._count = 0
        self._slap_until = float("-inf")
        self._pending: tuple[object, float] | None = None

    def press(self, key: object, now: float) -> str | None:
        """``"act"`` on this key now, ``"slap"`` (once per cluster), or None: acknowledge only."""
        clustered = now - self._last_at <= CLUSTER_GAP
        self._last_at = now
        if clustered:
            self._count += 1
            self._pending = None
            if self._count == SLAP_KEYS:
                self._slap_until = now + SLAP_CALM
                return "slap"
            return None
        self._count = 1
        if now < self._slap_until:
            self._pending = (key, now)
            return None
        return "act"

    def poll(self, now: float) -> object | None:
        """The key that was held back and turned out to be a deliberate poke, once."""
        if self._pending is None or now - self._pending[1] <= CLUSTER_GAP:
            return None
        key, self._pending = self._pending[0], None
        return key
