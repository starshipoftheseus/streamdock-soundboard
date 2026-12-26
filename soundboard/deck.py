"""The USB driver for the deck.

Everything the deck understands starts with "CRT": wake, brightness, clear, picture, show. A picture is announced with
its size and slot and follows as a JPEG in pieces. The deck reports each key going down and coming up. How this works
was learnt from open-source projects for these decks (see THIRD_PARTY.md) and checked on a real 293S V3."""
import io
import logging
import os
import threading
import time

from . import hid

USAGE_PAGE = 0xFFA0
MODELS = {(0x6603, 0x1014): "Stream Dock 293S V3"}
KEY_SIZE, SIDE_SIZE = (96, 96), (82, 96)
KEEP_ALIVE_S = 10    # without a sign of life the deck goes back to its own start picture
RETRY_S = 2
POSITIONS = [str(n) for n in range(1, 16)] + ["s1", "s2", "s3"]
log = logging.getLogger("deck")


def slot_of(position):
    """Our keys go row by row from the top left; the deck counts column by column from the top right."""
    if position.startswith("s"):
        return 15 + int(position[1:])
    row, column = divmod(int(position) - 1, 5)
    return (4 - column) * 3 + row + 1


POSITION_OF = {slot_of(p): p for p in POSITIONS}


def encode(image, position):
    """A picture the way the deck wants it: small, on its side, as a JPEG."""
    from PIL import Image
    size = SIDE_SIZE if position.startswith("s") else KEY_SIZE
    if image.size != size:
        image = image.resize(size, Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.convert("RGB").rotate(90, expand=True).save(out, "JPEG", quality=92)
    return out.getvalue()


def decode(report):
    """(position, is it down) for a report from the deck, or None if it's about something else."""
    start = report.find(b"ACK")
    if start < 0 or len(report) < start + 11:
        return None
    position = POSITION_OF.get(report[start + 9])
    return (position, bool(report[start + 10])) if position else None


class Deck:
    """Keeps the deck showing the right pictures, also after it was unplugged. Has its own threads: on_key and
    on_change are called from those."""

    def __init__(self, on_key=lambda position, down: None, on_change=lambda: None, brightness=60, open_device=None):
        self.on_key, self.on_change = on_key, on_change
        self.connected, self.name, self.problem, self.off = False, None, "Not connected", False
        self._brightness, self._sent_brightness = brightness, None
        self._wanted, self._shown = {}, {}
        self._open_device = open_device or (lambda: hid.open_first(MODELS, USAGE_PAGE))
        self._wake, self._quit, self._broken, self._thread = threading.Condition(), False, None, None
        self._listening, self._listener, self._down = False, None, set()

    # -- used by the rest of the program
    def start(self):
        if os.environ.get("SOUNDBOARD_NO_DECK"):
            self.problem = "Turned off (SOUNDBOARD_NO_DECK)"
            return
        self._thread = threading.Thread(target=self._work, name="deck", daemon=True)
        self._thread.start()

    def stop(self):
        with self._wake:
            self._quit = True
            self._wake.notify()
        if self._thread:
            self._thread.join(5)

    def set_picture(self, position, image):
        jpeg = encode(image, position)
        with self._wake:
            self._wanted[position] = jpeg
            self._wake.notify()

    def set_brightness(self, percent):
        with self._wake:
            self._brightness = percent
            self._wake.notify()

    def set_off(self, off):
        """Screens dark. The keys still work."""
        with self._wake:
            self.off = off
            self._wake.notify()

    # -- the thread that looks after the deck
    def _work(self):
        while not self._quit:
            device = None
            try:
                ids, device = self._open_device()
                self._begin(device, MODELS.get(ids, "Deck"))
                self._serve(device)
            except hid.NotFound:
                self._report("Not connected")
            except hid.InUse:
                self._report("Another program is using the deck. Close the Stream Dock app.")
            except OSError as e:
                self._report(f"Lost the connection ({e})")
            finally:
                if device:
                    self._let_go(device)
            with self._wake:
                if not self._quit:
                    self._wake.wait(RETRY_S)

    def _report(self, problem):
        news = self.connected or problem != self.problem
        self.connected, self.problem = False, problem
        if news:
            log.info("%s", problem)
            self.on_change()

    @staticmethod
    def _command(device, body):
        device.write(b"CRT\0\0" + body)

    def _begin(self, device, name):
        self._shown, self._sent_brightness, self._broken = {}, None, None
        self._command(device, b"DIS")
        self._command(device, b"CLE\0\0\0\xff")
        self._command(device, b"STP")
        self._listening = True
        self._listener = threading.Thread(target=self._listen, args=(device,), name="deck keys", daemon=True)
        self._listener.start()
        self.connected, self.name, self.problem = True, name, None
        log.info("connected: %s", name)
        self.on_change()

    def _let_go(self, device):
        """Close the deck, but never under the feet of the thread that is reading from it."""
        self._listening = False
        if self._listener:
            while self._listener.is_alive():
                device.cancel()
                self._listener.join(0.2)
            self._listener = None
        device.close()
        while self._down:  # unplugged with a key held down: it won't tell that it came up
            self.on_key(self._down.pop(), False)

    def _serve(self, device):
        while True:
            with self._wake:
                brightness = 0 if self.off else self._brightness
                changed = {p: jpeg for p, jpeg in self._wanted.items() if self._shown.get(p) != jpeg}
                if not changed and brightness == self._sent_brightness and not self._quit and not self._broken:
                    if not self._wake.wait(KEEP_ALIVE_S):
                        self._command(device, b"CONNECT")
                    continue
            if self._broken:
                raise self._broken
            if self._quit:
                self._command(device, b"CLE\0\0\0\xff")
                self._command(device, b"STP")
                return
            for position, jpeg in changed.items():
                self._command(device, b"BAT\0\0" + len(jpeg).to_bytes(2, "big") + bytes([slot_of(position)]))
                piece = device.output_size - 1
                for start in range(0, len(jpeg), piece):
                    device.write(jpeg[start:start + piece])
                self._shown[position] = jpeg
            if changed:
                self._command(device, b"STP")
            if brightness != self._sent_brightness:
                self._command(device, b"LIG\0\0" + bytes([brightness]))
                self._sent_brightness = brightness

    def _listen(self, device):
        try:
            while self._listening:
                report = device.read(1000)
                key = decode(report) if report else None
                if key:
                    (self._down.add if key[1] else self._down.discard)(key[0])
                    self.on_key(*key)
        except OSError as e:
            with self._wake:
                self._broken = e
                self._wake.notify()


def main():
    """Try the deck without the rest of the program: python -m soundboard.deck"""
    from PIL import Image, ImageDraw, ImageFont
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    deck = Deck(lambda p, down: print(f"key {p} {'down' if down else 'up'}", flush=True))
    for p in POSITIONS:
        size = SIDE_SIZE if p.startswith("s") else KEY_SIZE
        image = Image.new("RGB", size, "#1F618D")
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, size[0] - 1, size[1] - 1), outline="white", width=2)
        draw.text((size[0] / 2, size[1] / 2), p, font=ImageFont.load_default(36), fill="white", anchor="mm")
        deck.set_picture(p, image)
    deck.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        deck.stop()


if __name__ == "__main__":
    main()
