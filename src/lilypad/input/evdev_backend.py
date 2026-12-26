"""Pi input backend: python-evdev with an exclusive EVIOCGRAB grab.

Grabs EVERY event device that looks like a keyboard (the BlackWidow Chroma
exposes its media/macro keys on a second HID interface with its own event
node), so no keystroke of any kind can reach the console — no VT switching,
no SysRq, no Ctrl+Alt+Del. See RESEARCH.md §2.

Import of ``evdev`` is deferred so this module can be imported (for tests)
on non-Linux machines.
"""

from __future__ import annotations

import logging
import select
import time

from .base import KeyEvent

log = logging.getLogger(__name__)


class EvdevInputBackend:
    def __init__(self, name_filter: str | None = None) -> None:
        """``name_filter``: case-insensitive substring to select devices
        (e.g. "razer"). None grabs all keyboard-capable devices — the safe
        default for a locked-down appliance."""
        self._name_filter = name_filter
        self._devices: list = []
        self._held: dict[str, set[str]] = {}    # by device path: the keys that are down on it
        self.quit_requested = False  # parity with the SDL backend
        #: The last poll found that keys had gone down and up again unseen, and cannot say which.
        self.keys_lost = False

    def start(self) -> None:
        import evdev
        from evdev import ecodes

        for path in evdev.list_devices():
            try:
                dev = evdev.InputDevice(path)
            except OSError:
                continue
            caps = dev.capabilities().get(ecodes.EV_KEY, [])
            is_keyboard = ecodes.KEY_A in caps or ecodes.KEY_PLAYPAUSE in caps
            if not is_keyboard:
                dev.close()
                continue
            if self._name_filter and self._name_filter.lower() not in dev.name.lower():
                dev.close()
                continue
            try:
                dev.grab()  # EVIOCGRAB — exclusive access
            except OSError as exc:
                log.warning("could not grab %s (%s): %s", path, dev.name, exc)
                dev.close()
                continue
            log.info("grabbed %s (%s)", path, dev.name)
            self._devices.append(dev)
            self._held[dev.path] = set()

        if not self._devices:
            raise RuntimeError(
                "no keyboard event devices could be grabbed — is the keyboard "
                "plugged in, and is the service running as root?"
            )

    def poll(self) -> list[KeyEvent]:
        from evdev import ecodes

        events: list[KeyEvent] = []
        self.keys_lost = False
        if not self._devices:
            return events
        readable, _, _ = select.select(self._devices, [], [], 0)
        now = time.monotonic()
        for dev in readable:
            held = self._held[dev.path]
            before = len(events)
            dropped = skipping = touched = False
            try:
                for ev in dev.read():
                    if ev.type == ecodes.EV_SYN:
                        # Nobody read for so long that the kernel threw its queue away. What
                        # follows, up to the next report, is the rest of a report it cut in two.
                        if ev.code == ecodes.SYN_DROPPED:
                            dropped = skipping = True
                        elif ev.code == ecodes.SYN_REPORT:
                            skipping = False
                            touched = touched or ev.value == 0       # 1: only a key repeating
                        continue
                    if ev.type != ecodes.EV_KEY or skipping:
                        continue
                    if ev.value == 2:  # key repeat — mapper ignores anyway
                        continue
                    name = self._name(ev.code)
                    if name is None:
                        continue
                    pressed = ev.value == 1
                    if dropped and pressed == (name in held):
                        events.append(self._turn(held, name, not pressed, now))  # it was thrown away
                    events.append(self._turn(held, name, pressed, now))
            except OSError as exc:
                log.warning("device %s vanished: %s", dev.path, exc)
                self._drop(dev)
                events += [self._turn(held, name, False, now) for name in sorted(held)]
                continue
            if dropped:
                # Only now that every event is used: asking empties the queue of older ones.
                down = self._down_now(dev)
                events += [self._turn(held, name, False, now) for name in sorted(held - down)]
                events += [self._turn(held, name, True, now) for name in sorted(down - held)]
                # A key still held may have filled the queue all by itself, with its repeats.
                if (touched or not held) and not any(ev.pressed for ev in events[before:]):
                    self.keys_lost = True
        return events

    @staticmethod
    def _name(code: int) -> str | None:
        from evdev import ecodes

        keyname = ecodes.KEY.get(code)
        if isinstance(keyname, (list, tuple)):  # some codes alias
            keyname = keyname[0]
        return keyname.removeprefix("KEY_") if keyname is not None else None

    @staticmethod
    def _turn(held: set[str], name: str, pressed: bool, now: float) -> KeyEvent:
        (held.add if pressed else held.discard)(name)
        return KeyEvent(name=name, pressed=pressed, ts=now)

    def _down_now(self, dev) -> set[str]:
        """The keys the kernel says are down. If it does not say, none: a key wrongly taken for
        held would stay so for good. A device that has gone is dropped by the next read."""
        try:
            codes = dev.active_keys()
        except OSError as exc:
            log.warning("device %s does not say which keys are down: %s", dev.path, exc)
            return set()
        return {name for code in codes if (name := self._name(code)) is not None}

    def held_keys(self) -> frozenset[str]:
        return frozenset().union(*self._held.values())

    def _drop(self, dev) -> None:
        if dev in self._devices:
            self._devices.remove(dev)
        self._held.pop(dev.path, None)
        try:
            dev.close()
        except OSError:
            pass

    def stop(self) -> None:
        for dev in self._devices:
            try:
                dev.ungrab()
            except OSError:
                pass
            try:
                dev.close()
            except OSError:
                pass
        self._devices.clear()
        self._held.clear()
