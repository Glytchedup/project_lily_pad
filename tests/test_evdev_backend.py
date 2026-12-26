"""The Pi's input backend when nobody has read the keyboard for a while.

The kernel queues 64 events for a reader. When they overflow it throws them all away and leaves
``SYN_DROPPED``, the rest of the report it was in the middle of, and then whatever comes after.
``Device`` keeps such a queue, so these run without evdev or a keyboard.
"""

import sys
from types import SimpleNamespace

import pytest

from lilypad.input import evdev_backend
from lilypad.input.evdev_backend import EvdevInputBackend
from lilypad.input.mapper import KeyMapper

SYN, KEY, MSC = 0, 1, 4
REPORT, DROPPED = (SYN, 0, 0), (SYN, 3, 0)
CODES = {"BACKSPACE": 14, "Q": 16, "W": 17, "A": 30, "S": 31, "D": 32, "F": 33, "G": 34, "H": 35,
         "J": 36, "K": 37, "LEFTSHIFT": 42, "RIGHTSHIFT": 54, "COFFEE": 152}
NAMES = {code: f"KEY_{name}" for name, code in CODES.items()}
EXIT_COMBO = ("LEFTSHIFT", "RIGHTSHIFT", "BACKSPACE")


class Device:
    """One keyboard: the queue of the kernel's evdev driver, and the keys that are down."""

    SIZE = 64

    def __init__(self, path, name="keyboard"):
        self.path, self.name = path, name
        self.queue, self.down = [], set()
        self.fails = {}                              # method name: the error it raises
        self.closed = False

    def _put(self, event):
        self.queue.append(event)
        if len(self.queue) == self.SIZE:
            self.queue = [DROPPED, event]

    def key(self, name, value):
        code = CODES[name]
        (self.down.add if value else self.down.discard)(code)
        for event in ((MSC, 4, code), (KEY, code, value), REPORT):
            self._put(event)

    def tap(self, *names):
        for name in names:
            self.key(name, 1)
            self.key(name, 0)

    def repeats(self, name, count=100):
        """Held for a few seconds."""
        for _ in range(count):
            self._put((KEY, CODES[name], 2))
            self._put((SYN, 0, 1))

    # what the backend asks of python-evdev

    def _may_fail(self, method):
        if method in self.fails:
            raise self.fails[method]

    def read(self):
        self._may_fail("read")
        events, self.queue = self.queue, []
        for type_, code, value in events:
            yield SimpleNamespace(type=type_, code=code, value=value)

    def active_keys(self):
        self._may_fail("active_keys")
        self.queue = [event for event in self.queue if event[0] != KEY]      # as the kernel does
        return sorted(self.down)

    def capabilities(self):
        return {KEY: [CODES["A"]]}

    def grab(self): pass
    def ungrab(self): pass

    def close(self):
        self.closed = True


@pytest.fixture
def plugged(monkeypatch):
    """``plugged(count)``: the started backend and its keyboards."""
    def start(count=1):
        devices = {f"/dev/input/event{i}": Device(f"/dev/input/event{i}") for i in range(count)}
        ecodes = SimpleNamespace(EV_SYN=SYN, EV_KEY=KEY, SYN_REPORT=0, SYN_DROPPED=3,
                                 KEY_A=CODES["A"], KEY_PLAYPAUSE=164, KEY=NAMES)
        monkeypatch.setitem(sys.modules, "evdev", SimpleNamespace(
            ecodes=ecodes, list_devices=lambda: list(devices), InputDevice=devices.__getitem__))
        monkeypatch.setattr(evdev_backend.select, "select", lambda devices, *_: (
            [d for d in devices if d.queue or "read" in d.fails], [], []))
        backend = EvdevInputBackend()
        backend.start()
        return backend, *devices.values()

    return start


def seen(backend):
    return [("+" if event.pressed else "-") + event.name for event in backend.poll()]


def test_with_nothing_lost_every_event_passes_as_it_came(plugged):
    backend, board = plugged()
    board.tap("G")
    board.key("K", 1)
    board.repeats("K", 5)
    assert seen(backend) == ["+G", "-G", "+K"]
    assert backend.held_keys() == {"K"} and not backend.keys_lost
    board.key("K", 0)
    assert seen(backend) == ["-K"] and backend.held_keys() == frozenset()


@pytest.mark.parametrize("names", [["KEY_COFFEE", "KEY_SCREENLOCK"], ("KEY_COFFEE", "KEY_SCREENLOCK")])
def test_a_key_of_two_names_goes_by_one_however_it_is_heard_of(plugged, monkeypatch, names):
    monkeypatch.setitem(NAMES, CODES["COFFEE"], names)
    backend, board = plugged()
    board.key("COFFEE", 1)
    board.repeats("COFFEE")
    assert seen(backend) == ["+COFFEE"]
    board.key("COFFEE", 0)
    assert seen(backend) == ["-COFFEE"] and backend.held_keys() == frozenset()


@pytest.mark.parametrize("repeats", range(95, 105))         # wherever in a report the queue is cut
def test_a_key_held_until_the_queue_overflows_is_down(plugged, repeats):
    backend, board = plugged()
    board.key("G", 1)
    board.repeats("G", repeats)
    assert seen(backend) == ["+G"]
    assert backend.held_keys() == {"G"} and not backend.keys_lost
    board.repeats("G", 3)
    board.key("G", 0)
    assert seen(backend) == ["-G"] and backend.held_keys() == frozenset()


def test_the_parents_combo_held_through_an_overflow_is_held(plugged):
    backend, board = plugged()
    for name in EXIT_COMBO:
        board.key(name, 1)
    board.repeats("BACKSPACE")
    assert sorted(seen(backend)) == sorted(f"+{name}" for name in EXIT_COMBO)
    assert backend.held_keys() == set(EXIT_COMBO)


def test_a_key_let_go_in_the_overflow_comes_up(plugged):
    """It went down before anybody stopped reading, so the app has it down."""
    backend, board = plugged()
    board.key("K", 1)
    assert seen(backend) == ["+K"]
    board.repeats("K")
    board.key("K", 0)
    board.key("G", 1)
    board.repeats("G")
    assert seen(backend) == ["-K", "+G"]
    assert backend.held_keys() == {"G"}


def test_the_last_key_let_go_after_the_overflow_was_pressed_in_it(plugged):
    backend, board = plugged()
    board.key("G", 1)
    board.repeats("G")
    board.key("G", 0)
    assert seen(backend) == ["+G", "-G"]
    assert backend.held_keys() == frozenset() and not backend.keys_lost


def test_a_held_key_pressed_again_had_come_up(plugged):
    """The mapper takes a second key-down for a repeat, and would say nothing."""
    backend, board = plugged()
    mapper = KeyMapper()
    board.key("G", 1)
    assert [a.key for event in backend.poll() for a in mapper.feed(event)] == ["G"]
    board.key("G", 0)
    board.tap(*"ASDFHJKQWASD")
    board.key("G", 1)
    letters = [a.key for event in backend.poll() for a in mapper.feed(event) if a.kind == "letter"]
    assert letters[-1] == "G" and backend.held_keys() == {"G"}


@pytest.mark.parametrize("taps", range(8, 40))
def test_any_number_of_unread_taps_is_heard_of(plugged, taps):
    backend, board = plugged()
    mapper = KeyMapper()
    names = [("ASDFGHJKQW")[i % 10] for i in range(taps)]
    board.tap(*names)
    events = backend.poll()
    pressed = [event.name for event in events if event.pressed]
    assert pressed == names[len(names) - len(pressed):], "the last ones, in order"
    assert backend.keys_lost == (not pressed)
    assert [a.key for event in events for a in mapper.feed(event) if a.kind == "letter"] == pressed
    assert backend.held_keys() == frozenset() and mapper.held_count() == 0
    assert seen(backend) == [] and not backend.keys_lost, "said once"


@pytest.mark.parametrize("taps", range(1, 40))
@pytest.mark.parametrize("rested", [9, 16, 25])
def test_taps_beside_a_resting_key_are_heard_of(plugged, taps, rested):
    backend, board = plugged()
    board.key("K", 1)
    seen(backend)
    board.repeats("K", rested)
    board.tap(*("ASDFGHJQW"[i % 9] for i in range(taps)))
    assert any(event.pressed for event in backend.poll()) or backend.keys_lost


def test_a_key_resting_on_the_board_does_not_ask_to_be_heard(plugged):
    """Its repeats fill the queue at every change: the toy would never stay dark."""
    backend, board = plugged()
    board.key("K", 1)
    seen(backend)
    board.repeats("K")
    assert seen(backend) == [] and not backend.keys_lost
    assert backend.held_keys() == {"K"}


@pytest.mark.parametrize("first", [0, 1])
def test_each_keyboard_answers_for_its_own_keys(plugged, first):
    backend, *boards = plugged(2)
    quiet, busy = boards[first], boards[1 - first]
    quiet.key("LEFTSHIFT", 1)
    assert seen(backend) == ["+LEFTSHIFT"]
    busy.key("G", 1)
    busy.repeats("G")
    assert seen(backend) == ["+G"] and backend.held_keys() == {"LEFTSHIFT", "G"}
    busy.key("G", 0)
    assert seen(backend) == ["-G"]
    busy.tap(*"ASDFGHJKQWA")
    assert seen(backend) == [] and backend.keys_lost, "what the other one holds is no answer"
    assert backend.held_keys() == {"LEFTSHIFT"}


def test_a_keyboard_that_will_not_say_what_is_down_is_kept(plugged, caplog):
    backend, board = plugged()
    board.key("K", 1)
    seen(backend)
    board.repeats("K")
    board.fails["active_keys"] = OSError("not now")
    assert seen(backend) == ["-K"] and backend.keys_lost and backend.held_keys() == frozenset()
    assert "not now" in caplog.text and not board.closed
    del board.fails["active_keys"]
    board.key("K", 0)
    board.tap("G")
    assert seen(backend) == ["-K", "+G", "-G"]


def test_a_keyboard_that_goes_lets_go_of_its_keys_and_of_no_others(plugged):
    backend, one, other = plugged(2)
    one.key("K", 1)
    other.key("H", 1)
    seen(backend)
    one.fails["read"] = OSError("no such device")
    assert seen(backend) == ["-K"] and one.closed
    assert backend.held_keys() == {"H"}
    other.key("H", 0)
    assert seen(backend) == ["-H"]
    backend.stop()
    assert backend.held_keys() == frozenset() and other.closed
