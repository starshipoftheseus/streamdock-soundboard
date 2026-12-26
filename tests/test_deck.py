"""The USB driver, against a pretend deck that records every report."""
import io
import queue
import threading
import time

import pytest
from PIL import Image

from soundboard import deck as decks
from soundboard import hid
from soundboard.deck import POSITIONS, Deck, decode, encode, slot_of

WAKE, CLEAR, SHOW, ALIVE = b"CRT\0\0DIS", b"CRT\0\0CLE\0\0\0\xff", b"CRT\0\0STP", b"CRT\0\0CONNECT"
IDS = (0x6603, 0x1014)


def light(percent):
    return b"CRT\0\0LIG\0\0" + bytes([percent])


def report(slot, down):
    """As the real deck sends it: 00 41 43 4b 00 00 4f 4b 00 00 <slot> <down> and zeros."""
    return (b"\0ACK\0\0OK\0\0" + bytes([slot, down])).ljust(513, b"\0")


class FakeDevice:
    input_size, output_size = 513, 1025

    def __init__(self):
        self.writes, self.reads, self.closed, self.broken = [], queue.Queue(), False, False
        self.reading = 0

    def write(self, payload):
        if self.broken:
            raise OSError("unplugged")
        assert not self.closed
        assert len(self.writes) < 2000, "the driver keeps sending"
        self.writes.append(bytes(payload))

    def read(self, timeout_ms):
        assert not self.closed
        self.reading += 1
        try:
            item = self.reads.get(timeout=timeout_ms / 1000)
        except queue.Empty:
            return None
        finally:
            self.reading -= 1
        if isinstance(item, Exception):
            raise item
        return item

    def cancel(self):
        self.reads.put(None)

    def close(self):
        assert not self.reading, "closed while another thread was reading from it"
        self.closed = True


class Usb:
    """Hands out what is plugged in: devices, or the errors of trying."""

    def __init__(self, *items):
        self.items, self.tries = list(items), 0

    def __call__(self):
        self.tries += 1
        item = self.items.pop(0) if len(self.items) > 1 else self.items[0]
        if isinstance(item, Exception):
            raise item
        return IDS, item


def wait_for(condition, seconds=2):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "it never happened"
        time.sleep(0.002)


def threads():
    return [t for t in threading.enumerate() if t.name in ("deck", "deck keys")]


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.delenv("SOUNDBOARD_NO_DECK")
    monkeypatch.setattr(decks, "RETRY_S", 0.01)
    assert not threads()
    yield
    assert not threads(), "a thread was left behind"


@pytest.fixture
def make():
    made = []

    def build(usb=None, **kw):
        device = FakeDevice()
        d = Deck(open_device=usb or Usb(device), **kw)
        d.device = device
        made.append(d)
        return d

    yield build
    for d in made:
        d.stop()


def picture(color="red", position="1"):
    return Image.new("RGB", (192, 192) if not position.startswith("s") else (164, 192), color)


def announce(jpeg, position):
    return b"CRT\0\0BAT\0\0" + len(jpeg).to_bytes(2, "big") + bytes([slot_of(position)])


def sent_pictures(writes):
    """[(slot, jpeg)] put together from the announcements and the pieces that follow them."""
    out, left = [], 0
    for data in writes:
        if left:
            assert len(data) == min(1024, left)
            out[-1][1] += data
            left -= len(data)
        elif data.startswith(b"CRT\0\0BAT\0\0"):
            left = int.from_bytes(data[10:12], "big")
            out.append([data[12], b""])
    assert not left
    return [tuple(p) for p in out]


def started(make, **kw):
    d = make(**kw)
    d.start()
    wait_for(lambda: d.device.writes and d.device.writes[-1].startswith(b"CRT\0\0LIG"))
    return d


# ---- the layout of the deck --------------------------------------------------------------------------------------------
def test_slots_count_column_by_column_from_the_top_right():
    assert [slot_of(str(n)) for n in range(1, 16)] == [13, 10, 7, 4, 1, 14, 11, 8, 5, 2, 15, 12, 9, 6, 3]
    assert (slot_of("1"), slot_of("5"), slot_of("15")) == (13, 1, 3)
    assert [slot_of(p) for p in ("s1", "s2", "s3")] == [16, 17, 18]
    assert sorted(map(slot_of, POSITIONS)) == list(range(1, 19)) and len(POSITIONS) == 18


def test_reports_from_the_real_deck():
    real = bytes.fromhex("0041434b00004f4b0000020100").ljust(513, b"\0")
    assert decode(real) == ("10", True)  # slot 2 is the second key of the right column
    assert decode(real[:11] + b"\0" + real[12:]) == ("10", False)
    assert decode(report(13, 1)) == ("1", True) and decode(report(16, 0)) == ("s1", False)


@pytest.mark.parametrize("data", [b"", bytes(513), report(0, 1), report(19, 1), b"\0ACK\0\0OK\0\0\x01", b"ACK"])
def test_other_reports_are_ignored(data):
    assert decode(data) is None


@pytest.mark.parametrize("position, size, turned", [("1", (96, 96), (96, 96)), ("s2", (82, 96), (96, 82))])
def test_pictures_are_small_jpegs_on_their_side(position, size, turned):
    image = Image.new("RGB", (size[0] * 2, size[1] * 2), "blue")
    image.paste("red", (0, 0, size[0] * 2, size[1]))  # the top half
    out = Image.open(io.BytesIO(encode(image, position)))
    assert out.format == "JPEG" and out.size == turned
    # turned a quarter to the left: what was at the top is now on the left
    left, right = out.getpixel((5, turned[1] // 2)), out.getpixel((turned[0] - 5, turned[1] // 2))
    assert left[0] > 200 > left[2] and right[2] > 200 > right[0]


# ---- talking to it ---------------------------------------------------------------------------------------------------
def test_on_connecting_it_is_woken_cleared_and_drawn(make):
    changes = []
    d = make(brightness=45, on_change=lambda: changes.append(d.connected))
    d.set_picture("1", picture())
    d.set_picture("s3", picture("blue", "s3"))
    d.start()
    wait_for(lambda: d.device.writes and d.device.writes[-1] == light(45))
    writes = d.device.writes
    assert writes[:3] == [WAKE, CLEAR, SHOW]
    one, side = encode(picture(), "1"), encode(picture("blue", "s3"), "s3")
    assert writes[3] == announce(one, "1") and writes[3][-1] == 13
    assert sent_pictures(writes) == [(13, one), (18, side)]
    assert writes[-2:] == [SHOW, light(45)] and writes.count(SHOW) == 2
    assert (d.connected, d.name, d.problem) == (True, "Stream Dock 293S V3", None) and changes == [True]


def test_long_pictures_go_in_pieces_of_1024_bytes(make):
    noise = Image.effect_noise((96, 96), 100).convert("RGB")
    d = started(make)
    d.device.writes.clear()
    d.set_picture("7", noise)
    wait_for(lambda: SHOW in d.device.writes)
    jpeg = encode(noise, "7")
    assert len(jpeg) > 3000
    pieces = d.device.writes[1:-1]
    assert [len(p) for p in pieces[:-1]] == [1024] * (len(pieces) - 1) and 0 < len(pieces[-1]) <= 1024
    assert d.device.writes[0] == announce(jpeg, "7") and b"".join(pieces) == jpeg and d.device.writes[-1] == SHOW


def test_only_changed_pictures_are_sent(make):
    d = started(make)
    d.set_picture("1", picture("red"))
    d.set_picture("2", picture("green"))
    wait_for(lambda: len(sent_pictures(d.device.writes)) == 2 and d.device.writes[-1] == SHOW)
    d.device.writes.clear()
    d.set_picture("1", picture("red"))
    d.set_picture("2", picture("blue"))
    wait_for(lambda: SHOW in d.device.writes)
    time.sleep(0.03)
    assert [slot for slot, _ in sent_pictures(d.device.writes)] == [slot_of("2")]
    d.device.writes.clear()
    d.set_picture("2", picture("blue"))
    d.set_brightness(60)
    time.sleep(0.03)
    assert d.device.writes == []


def test_brightness_and_screens_off_and_on(make):
    d = started(make, brightness=60)
    for change, expected in ((lambda: d.set_brightness(20), 20), (lambda: d.set_off(True), 0),
                             (lambda: d.set_off(False), 20)):
        d.device.writes.clear()
        change()
        wait_for(lambda: d.device.writes)
        assert d.device.writes == [light(expected)]
    d.set_off(True)
    wait_for(lambda: d.device.writes[-1] == light(0))
    d.device.writes.clear()
    d.set_brightness(90)  # while dark: stays dark
    time.sleep(0.03)
    assert d.device.writes == []
    d.set_off(False)
    wait_for(lambda: d.device.writes == [light(90)])


def test_keys_are_reported_from_the_deck(make):
    pressed = []
    d = started(make, on_key=lambda *a: pressed.append(a))
    for data in (report(13, 1), bytes(513), report(13, 0), report(16, 1)):
        d.device.reads.put(data)
    wait_for(lambda: len(pressed) == 3)
    assert pressed == [("1", True), ("1", False), ("s1", True)]


def test_a_quiet_deck_is_kept_awake(make, monkeypatch):
    monkeypatch.setattr(decks, "KEEP_ALIVE_S", 0.02)
    d = started(make)
    d.device.writes.clear()
    wait_for(lambda: len(d.device.writes) >= 3)
    assert set(d.device.writes) == {ALIVE}


@pytest.mark.parametrize("how", ["write", "read"])
def test_after_unplugging_everything_is_sent_again(make, how):
    first, second = FakeDevice(), FakeDevice()
    changes = []
    d = make(usb=Usb(first, hid.NotFound("x"), hid.NotFound("x"), second), brightness=35,
             on_change=lambda: changes.append((d.connected, d.problem)))
    d.set_picture("1", picture("red"))
    d.set_picture("2", picture("blue"))
    d.start()
    wait_for(lambda: light(35) in first.writes)
    if how == "write":
        first.broken = True
        d.set_picture("1", picture("green"))
    else:
        first.reads.put(OSError("unplugged"))
    wait_for(lambda: light(35) in second.writes)
    assert first.closed and second.writes[:3] == [WAKE, CLEAR, SHOW]
    last = encode(picture("green" if how == "write" else "red"), "1")
    assert sent_pictures(second.writes) == [(13, last), (10, encode(picture("blue"), "2"))]
    assert [connected for connected, _ in changes] == [True, False, False, True]
    assert "unplugged" in changes[1][1] and changes[2][1] == "Not connected"
    assert d.connected and d.problem is None and len(threads()) == 2


@pytest.mark.parametrize("error, says", [
    (hid.InUse("x"), "Another program is using the deck. Close the Stream Dock app."),
    (hid.NotFound("x"), "Not connected"),
    (OSError("odd"), "Lost the connection (odd)"),
])
def test_why_there_is_no_deck(make, error, says):
    changes, usb = [], Usb(error)
    d = make(usb=usb, on_change=lambda: changes.append(1))
    d.set_picture("1", picture())
    d.start()
    wait_for(lambda: usb.tries >= 5)
    assert (d.connected, d.problem) == (False, says)
    assert len(changes) == (0 if says == "Not connected" else 1)  # told once, not on every try


def test_stopping_clears_the_deck_and_closes_it(make):
    d = started(make)
    d.device.writes.clear()
    began = time.monotonic()
    d.stop()
    assert time.monotonic() - began < 1
    assert d.device.writes == [CLEAR, SHOW] and d.device.closed and not threads()


def test_stopping_without_a_deck_returns_at_once(make, monkeypatch):
    monkeypatch.setattr(decks, "RETRY_S", 30)
    d = make(usb=Usb(hid.NotFound("x")))
    d.start()
    time.sleep(0.02)
    began = time.monotonic()
    d.stop()
    assert time.monotonic() - began < 1 and not threads()


def test_it_can_be_turned_off(make, monkeypatch):
    monkeypatch.setenv("SOUNDBOARD_NO_DECK", "1")
    d = make()
    d.start()
    assert "Turned off" in d.problem and not threads()


# ---- hid.py, without Windows' part ----------------------------------------------------------------------------------
@pytest.mark.parametrize("payload", [b"CRT\0\0DIS", bytes(range(256)) * 4])
def test_a_report_starts_with_the_report_number_and_is_padded(payload):
    device = object.__new__(hid.Device)
    device.output_size, device._handle = 1025, 1
    written = []

    def do(_function, buffer, size, _timeout):
        written.append(buffer.raw[:size])
        return size

    device._do = do
    device.write(payload)
    assert written == [(b"\0" + payload).ljust(1025, b"\0")] and len(written[0]) == 1025
    device._do = lambda *_a: None
    with pytest.raises(OSError, match="doesn't answer"):
        device.write(payload)


def test_unplugging_lets_go_of_keys_that_were_held(make):
    first, pressed = FakeDevice(), []
    d = make(usb=Usb(first, hid.NotFound("x")), on_key=lambda position, down: pressed.append((position, down)))
    d.start()
    first.reads.put(report(13, 1))
    first.reads.put(report(10, 1))
    first.reads.put(report(10, 0))
    first.reads.put(OSError("unplugged"))
    wait_for(lambda: len(pressed) == 4)
    assert pressed == [("1", True), ("2", True), ("2", False), ("1", False)]
