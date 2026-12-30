"""Mixing: any number of sounds into one stream of samples. Used for every speaker, AirPlay or this PC."""
import asyncio
import time
from collections import OrderedDict

import miniaudio
import numpy as np

from . import UserError

RATE, CHANNELS = 44100, 2
CONNECT_TIMEOUT_S = 8       # how long a key press waits for a speaker that isn't connected yet


# ---- decoding --------------------------------------------------------------------------------------------------
class ClipCache:
    """Decoded sounds, ready to mix. The least recently used are dropped once they take too much memory."""

    def __init__(self, max_bytes=300 * 1024 * 1024):
        self.max_bytes = max_bytes
        self.clips = OrderedDict()   # (path, mtime, size) -> samples
        self.busy = {}               # the same key -> Future, so two presses don't decode a file twice
        self.slots = asyncio.Semaphore(2)

    @staticmethod
    def _decode(path):
        # From memory: miniaudio can't open file names with accents or other non-English letters on Windows
        clip = miniaudio.decode(path.read_bytes(), miniaudio.SampleFormat.SIGNED16, CHANNELS, RATE)
        return np.frombuffer(clip.samples, dtype=np.int16).reshape(-1, CHANNELS)

    async def get(self, path):
        try:
            st = path.stat()
        except OSError:
            raise UserError(f"Missing audio file: {path.name}") from None
        key = (path, st.st_mtime_ns, st.st_size)
        if key in self.clips:
            self.clips.move_to_end(key)
            return self.clips[key]
        if key not in self.busy:
            self.busy[key] = asyncio.ensure_future(self._load(key))
        return await asyncio.shield(self.busy[key])

    async def _load(self, key):
        try:
            async with self.slots:
                samples = await asyncio.get_running_loop().run_in_executor(None, self._decode, key[0])
        except (miniaudio.MiniaudioError, OSError):
            raise UserError(f"{key[0].name} can't be read as audio. Is it really a sound file, and not damaged?") from None
        finally:
            self.busy.pop(key, None)
        if not len(samples):
            raise UserError(f"{key[0].name} has no sound in it.")
        self.clips[key] = samples
        while sum(c.nbytes for c in self.clips.values()) > self.max_bytes and len(self.clips) > 1:
            self.clips.popitem(last=False)
        return samples


def chime(count):
    """`count` short dings, to tell speakers apart."""
    t = np.arange(int(RATE * 0.35)) / RATE
    ding = (np.sin(2 * np.pi * 880 * t) + 0.5 * np.sin(2 * np.pi * 1320 * t)) * np.exp(-t * 9)
    one = np.concatenate([ding, np.zeros(int(RATE * 0.15))]) * 0.5 * 32767
    return np.repeat(np.tile(one, count).astype(np.int16)[:, None], CHANNELS, axis=1)


# ---- mixing ----------------------------------------------------------------------------------------------------
class Voice:
    """One playing sound."""

    def __init__(self, samples, loop=False, gain=1.0, fade_ms=0, start_s=0.0):
        self.samples, self.loop = samples, loop
        self.pos = self.begin = min(int(start_s * RATE), len(samples) - 1)
        self.gain, self.target, self.step = gain, gain, 0.0
        self.stopping = self.done = False
        self.heard = time.monotonic()  # when it last moved on, or was started
        if fade_ms > 0:
            self.gain = 0.0
            self.fade_to(gain, fade_ms)

    @property
    def stale(self):
        """A one-shot that waited too long, to start or after being cut off. Better silent than minutes late."""
        return not self.loop and time.monotonic() - self.heard > CONNECT_TIMEOUT_S + 2

    def fade_to(self, target, ms, stop=False):
        self.target, self.stopping = target, stop
        frames = ms / 1000 * RATE
        if frames < 1:
            self.gain = target
            self.done = self.done or stop
        else:
            self.step = (target - self.gain) / frames

    def render(self, out):
        """Add this sound's next len(out) frames to `out`."""
        self.heard = time.monotonic()
        n = len(out)
        if self.gain != self.target:
            ramp = self.gain + self.step * np.arange(1, n + 1)
            ramp = np.minimum(ramp, self.target) if self.step > 0 else np.maximum(ramp, self.target)
            self.gain = float(ramp[-1])
        else:
            ramp = np.full(n, self.gain)
        filled, total = 0, len(self.samples)
        while filled < n and not self.done:
            take = min(n - filled, total - self.pos)
            out[filled:filled + take] += self.samples[self.pos:self.pos + take] * ramp[filled:filled + take, None]
            filled += take
            self.pos += take
            if self.pos >= total:
                self.pos = self.begin if self.loop else 0  # a repeating sound comes back to where it started
                self.done = not self.loop
        if self.stopping and self.gain == self.target:
            self.done = True


def mix(voices, nframes, gain=1.0):
    """The next nframes of all sounds together, as 16-bit samples. Sounds that end are taken out of `voices`."""
    out = np.zeros((nframes, CHANNELS), dtype=np.float32)
    for vid, voice in list(voices.items()):
        voice.render(out)
        if voice.done:
            voices.pop(vid, None)
    return np.clip(out * gain, -32768, 32767).astype(np.int16)
