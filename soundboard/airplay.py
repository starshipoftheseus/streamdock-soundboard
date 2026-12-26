"""AirPlay speakers: one live stream per speaker, with any number of sounds mixed into it.

pyatv normally streams one file and stops. Here it streams an endless source instead (MixerSource), so sounds can
start and stop at any time. That needs a few changes inside pyatv, collected in _patch_pyatv(); they rely on its
internals, which is why requirements.txt pins the exact version."""
import asyncio
import contextvars
import json
import logging
import time
import unicodedata

import pyatv
import pyatv.exceptions
import pyatv.protocols.raop as raop
from pyatv.const import Protocol
from pyatv.interface import MediaMetadata
from pyatv.protocols.raop import protocols as raop_protocols
from pyatv.protocols.raop import stream_client as raop_stream
from pyatv.protocols.raop.audio_source import AudioSource
from pyatv.protocols.raop.protocols import airplayv2

from . import CACHE, UserError
from .mixer import CHANNELS, RATE, mix

MAX_RETRY_S = 60
GAP_S = 5  # no speaker waits this long for more sound
log = logging.getLogger("speakers")


# ---- the endless stream -------------------------------------------------------------------------------------------
class MixerSource(AudioSource):
    """What pyatv streams: every sound the speaker is playing, or silence. Ends only when closed."""

    sample_rate, channels, sample_size, duration = RATE, CHANNELS, 2, 0

    def __init__(self, voices, on_start=lambda: None, on_gap=lambda: None):
        self.voices, self.closed, self._on_start, self._on_gap = voices, False, on_start, on_gap
        self._last_read = None

    async def readframes(self, nframes):
        if self.closed:
            return self.NO_FRAMES
        if self._on_start:  # the first read means the speaker has accepted the stream
            self._on_start()
            self._on_start = None
        now = time.monotonic()
        if self._last_read and now - self._last_read > GAP_S:
            # The PC was asleep. pyatv would now send everything it missed at once: hours of it, without a pause
            self.closed = True
            self._on_gap()
            return self.NO_FRAMES
        self._last_read = now
        # Big-endian samples: what pyatv's own sources hand over on Windows
        return mix(self.voices, nframes).astype(">i2").tobytes()

    async def get_metadata(self):
        return MediaMetadata(title="Soundboard", artist="Stream Dock Soundboard")


# ---- pyatv changes ---------------------------------------------------------------------------------------------
_streaming_speaker = contextvars.ContextVar("streaming_speaker", default=None)


def _patch_pyatv():
    # 1. Let stream_file() take our live mixer as it is
    open_source = raop.open_source

    async def patched_open_source(source, sample_rate, channels, sample_size):
        if not isinstance(source, MixerSource):
            return await open_source(source, sample_rate, channels, sample_size)
        if (sample_rate, channels, sample_size) != (RATE, CHANNELS, 2):
            raise RuntimeError(f"speaker wants {sample_rate} Hz, {channels} channels, {sample_size * 8} bit audio, which isn't supported")
        return source

    raop.open_source = patched_open_source

    # 2. pyatv asks speakers to buffer 1.5 s. Use the speaker's own latencyMs, so key presses are heard sooner
    reset = raop_protocols.StreamContext.reset

    def patched_reset(self):
        reset(self)
        self.speaker = _streaming_speaker.get()
        if self.speaker:
            self.latency = int(RATE * self.speaker.latency_ms / 1000)

    raop_protocols.StreamContext.reset = patched_reset

    # 3. A speaker can drop the stream (someone else plays to it, Wi-Fi) and pyatv keeps sending into nothing.
    #    The only sign is that its keep-alive starts failing, which pyatv ignores
    async def patched_feedback_loop(self):
        worked, fails = False, 0
        while True:
            try:
                await self.rtsp.feedback()
                worked, fails = True, 0
            except pyatv.exceptions.HttpError:
                pass  # it answered, it just doesn't do keep-alives
            except Exception as e:
                fails += 1
                speaker = getattr(self.context, "speaker", None)
                if worked and fails >= 2 and speaker:
                    speaker.drop(f"stopped answering ({type(e).__name__})")
                    return
            await asyncio.sleep(airplayv2.FEEDBACK_INTERVAL)

    airplayv2.AirPlayV2._feedback_task_loop = patched_feedback_loop

    # 4. Count the packets a speaker asks for again: the first sign of weak Wi-Fi
    retransmit = raop_stream.ControlClient._retransmit_lost_packets

    def patched_retransmit(self, request, addr):
        speaker = getattr(self.context, "speaker", None)
        if speaker:
            speaker.lost_packets += request.lost_packets
        return retransmit(self, request, addr)

    raop_stream.ControlClient._retransmit_lost_packets = patched_retransmit


_patch_pyatv()


# ---- speakers --------------------------------------------------------------------------------------------------
def same_name(a, b):
    """Compare names the way people read them: iPhones type a curly ’ in "Sam’s Room", keyboards a straight one."""
    def plain(s):
        return unicodedata.normalize("NFC", s).replace("\u2019", "'").strip().casefold()
    return plain(a) == plain(b)


async def discover(timeout=6):
    """[(name, model, address)] of every AirPlay speaker on the network."""
    found = await pyatv.scan(asyncio.get_running_loop(), timeout=timeout)
    return sorted((c.name, c.device_info.raw_model or str(c.device_info.model), str(c.address))
                  for c in found if c.get_service(Protocol.RAOP))


class AddressBook:
    """Remembers each speaker's last address. Asking one address is instant; searching the network takes 5 s."""

    def __init__(self, file=CACHE / "speakers.json"):
        self.file = file
        try:
            self.known = dict(json.loads(file.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            self.known = {}

    def save(self, name, address):
        if self.known.get(name) == address:
            return
        self.known[name] = address
        try:
            self.file.parent.mkdir(exist_ok=True)
            self.file.write_text(json.dumps(self.known, indent=1), encoding="utf-8")
        except OSError as e:
            log.warning("couldn't save %s: %s", self.file.name, e)


class Speaker:
    def __init__(self, name, volume=40, latency_ms=500, addresses=None, always_on=False):
        self.name, self.volume, self.latency_ms, self.always_on = name, volume, latency_ms, always_on
        self.addresses = addresses or AddressBook()
        self.voices = {}
        self.state = "idle"
        self.ready = asyncio.Event()     # set while the speaker is taking audio
        self.last_used = time.monotonic()
        self.lost_packets = 0
        self._retry_now = asyncio.Event()
        self._task = self._mixer = self._last_problem = self._atv = None

    # -- sounds
    def play(self, vid, voice):
        self.voices[vid] = voice
        self.connect()

    def stop(self, vid, fade_ms):
        voice = self.voices.get(vid)
        if voice and self.ready.is_set():
            voice.fade_to(0.0, fade_ms, stop=True)
        else:  # not streaming, so nothing would ever finish the fade
            self.voices.pop(vid, None)

    def forget_stale(self):
        for vid in [v for v, voice in self.voices.items() if voice.stale]:
            del self.voices[vid]

    async def set_volume(self, volume):
        self.volume = volume
        if self._atv:
            await self._atv.audio.set_volume(volume)

    # -- connection
    def connect(self):
        self.last_used = time.monotonic()
        if self.ready.is_set():
            return
        self.state = "connecting"
        self._retry_now.set()
        if not self._task or self._task.done():
            self._task = asyncio.ensure_future(self._run())

    def close_stream(self):
        if self._mixer:
            self._mixer.closed = True
            self.ready.clear()  # a press from here on waits for the next connection

    def drop(self, why):
        log.warning("%s: %s", self.name, why)
        self.close_stream()

    def close_if_idle(self, idle_s):
        if idle_s and self._mixer and not self.voices and time.monotonic() - self.last_used > idle_s:
            self.close_stream()

    async def shut_down(self):
        """End the stream properly. A speaker that isn't told stays busy for several seconds."""
        self.voices.clear()
        self.always_on = False
        if not self._task or self._task.done():
            return
        if self.ready.is_set():
            self.close_stream()
        else:
            self._task.cancel()
        await asyncio.wait([self._task], timeout=3)

    async def _find(self):
        loop, seen = asyncio.get_running_loop(), []
        address = self.addresses.known.get(self.name)
        for hosts in ([address], None) if address else (None,):
            try:
                found = await pyatv.scan(loop, timeout=3 if hosts else 5, hosts=hosts)
            except Exception as e:
                if hosts is None:
                    raise
                log.info("%s isn't at its old address any more (%s)", self.name, e)
                continue
            for conf in found:
                if same_name(conf.name, self.name):
                    self.addresses.save(self.name, str(conf.address))
                    return conf
            seen = sorted({c.name for c in found})
        raise UserError(f"not found on the network (found: {', '.join(seen) or 'no speakers at all'})")

    def _started(self):
        self.state, self._last_problem = "streaming", None
        self.forget_stale()
        self.ready.set()
        log.info("%s: connected", self.name)

    def _failed(self, e, had_started):
        cause = e.__cause__ or e  # pyatv hides the reason behind "an error occurred during streaming"
        text = str(cause) or type(cause).__name__
        if not had_started and isinstance(e, (pyatv.exceptions.AuthenticationError, pyatv.exceptions.ProtocolError)):
            text += '. In the Home app, set "Allow Speaker & TV Access" to "Anyone on the Same Network"'
        self.state = f"error: {text}"
        if text != self._last_problem:  # once, not on every retry
            log.warning("%s: %s", self.name, text)
            self._last_problem = text

    async def _run(self):
        """Stay connected while there is something to play, waiting longer after every failed try."""
        _streaming_speaker.set(self)
        wait = 1
        while True:
            atv, began = None, time.monotonic()
            self._retry_now.clear()
            try:
                atv = await pyatv.connect(await self._find(), asyncio.get_running_loop(), protocol=Protocol.RAOP)
                await atv.audio.set_volume(self.volume)
                self._atv = atv
                self._mixer = MixerSource(self.voices, self._started, lambda: self.drop("the PC was asleep, connecting again if needed"))
                await atv.stream.stream_file(self._mixer)
                self.state = "idle"
            except Exception as e:
                self._failed(e, self.ready.is_set())
            finally:
                self.ready.clear()
                self._mixer = self._atv = None
                if atv:
                    await asyncio.gather(*atv.close(), return_exceptions=True)
            wait = 1 if time.monotonic() - began > 30 else min(wait * 2, MAX_RETRY_S)
            self.forget_stale()
            if self.voices or self.always_on:
                try:
                    await asyncio.wait_for(self._retry_now.wait(), wait)  # a key press retries at once
                except TimeoutError:
                    pass
                self.forget_stale()
            # Reconnect only for sounds that are still wanted: someone else may be using the speaker now
            if not self.voices and not self.always_on:
                log.info("%s: disconnected", self.name)
                return
            if not self.state.startswith("error"):
                self.state = "connecting"
