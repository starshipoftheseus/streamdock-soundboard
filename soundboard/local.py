"""This PC as a speaker. Works like airplay.Speaker, so everything else treats the two the same."""
import asyncio
import logging
import os
import threading
import time

import miniaudio

from . import UserError
from .mixer import CHANNELS, RATE, mix

IDLE_CLOSE_S = 20  # closing the device lets Windows pick the current default output next time
STUCK_S = 3        # a working device asks for more many times a second
log = logging.getLogger("speakers")


class SilentDevice:
    """Takes the samples at normal speed and throws them away. For tests and PCs that must stay quiet."""

    def start(self, source):
        self._go = True
        threading.Thread(target=self._pull, args=(source,), daemon=True).start()

    def _pull(self, source):
        while self._go:
            source.send(RATE // 50)
            time.sleep(0.02)

    def close(self):
        self._go = False


def open_device():
    if os.environ.get("SOUNDBOARD_SILENT"):
        return SilentDevice()
    return miniaudio.PlaybackDevice(miniaudio.SampleFormat.SIGNED16, CHANNELS, RATE, buffersize_msec=60)


class LocalSpeaker:
    name, latency_ms = "local", 60

    def __init__(self, volume=100):
        self.volume, self.voices, self.state = volume, {}, "idle"
        self.ready = asyncio.Event()
        self.last_used = time.monotonic()
        self._device = self._opening = None
        self._asked = self._asked_before = 0.0  # when the device last asked for sound, now and at the last look

    def play(self, vid, voice):
        if self._device and time.monotonic() - self._asked > STUCK_S:
            self._give_up()
        self.voices[vid] = voice
        self.connect()

    def stop(self, vid, fade_ms):
        voice = self.voices.get(vid)
        if voice and self.ready.is_set():
            voice.fade_to(0.0, fade_ms, stop=True)
        else:
            self.voices.pop(vid, None)

    async def set_volume(self, volume):
        self.volume = volume

    def connect(self):
        self.last_used = time.monotonic()
        if not self._device and not self._opening:
            self.state = "connecting"
            self._opening = asyncio.ensure_future(self._open())

    async def _open(self):
        try:
            device = await asyncio.to_thread(open_device)
            source = self._samples()
            next(source)
            self._asked, self._asked_before = time.monotonic(), 0.0
            device.start(source)
            self._device, self.state = device, "streaming"
            self.ready.set()
        except miniaudio.MiniaudioError as e:
            self.state = f"error: this PC has no working sound output ({e})"
            log.warning("local: %s", self.state)
        finally:
            self._opening = None

    def _samples(self):
        """Asked for more by the sound device's own thread."""
        frames = yield b""
        while True:
            self._asked = time.monotonic()
            frames = yield mix(self.voices, frames, self.volume / 100).tobytes()

    def _give_up(self):
        """The device stopped asking for sound (unplugged?). Nothing in it would ever end; the next key opens a new one."""
        log.warning("local: the PC's sound output stopped working, opening it again for the next sound")
        self.voices.clear()
        self._close()

    def close_if_idle(self, _idle_s=None):
        """Called every few seconds."""
        if self._device and self._asked == self._asked_before:  # not by the clock: it jumps when the PC sleeps
            return self._give_up()
        self._asked_before = self._asked
        if self.voices:
            self.last_used = time.monotonic()
        elif self._device and time.monotonic() - self.last_used > IDLE_CLOSE_S:
            self._close()

    def _close(self):
        self.ready.clear()
        device, self._device = self._device, None
        self.state = "idle"
        if device:
            device.close()

    async def shut_down(self):
        self.voices.clear()
        if self._opening:
            await asyncio.wait([self._opening], timeout=3)
        self._close()
