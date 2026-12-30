"""Sounds, scenes, timers and speaker volume."""
import asyncio
import random
import time

from .. import UserError, library
from ..action import Action, Field

SOUND_COLOR, MUSIC_FADE_MS, PREPARE_S = "#E67E22", 1500, 60
MODES = [("shot", "Play once, every press again"), ("toggle", "Play once, press again to stop"), ("loop", "Repeat until pressed again"),
         ("hold", "Repeat while the key is held"), ("music", "Music: repeat, and fade out other music"),
         ("track", "Music: play once, and fade out other music")]


def speaker_marks(app, wanted):
    """The little signs that show where a key plays. Only useful if there is a choice."""
    speakers = app.cfg["speakers"]
    if wanted == "all" and speakers:
        return ("all",)
    if len(speakers) < 2 and wanted != "local":
        return ()
    names = wanted if isinstance(wanted, list) else [wanted]
    return tuple("PC" if n == "local" else "?" if n == "random" else speakers[n]["mark"] for n in names if n in speakers or n in ("local", "random"))[:3]


class Sound(Action):
    id, name, category, icon, color = "sound", "Play a sound", "Sound", "speaker", SOUND_COLOR
    description = "Plays a sound from the sounds folder on a speaker or this PC. With several sounds, a random one each time."
    fields = [
        Field("files", "sounds", "Sound", required=True, help="Several sounds: a random one each time"),
        Field("mode", "choice", "How it plays", options=MODES),
        Field("speaker", "speaker", "Speaker"),
        Field("volume", "number", "Volume", 80, min=0, max=100, unit="%"),
        Field("startAt", "number", "Start at", 0, min=0, max=86400, unit="s",
              help="Skip the beginning: start this far into the sound. Repeating sounds come back to this point, not to the beginning"),
        Field("fade", "number", "Fade out", 0.3, min=0, max=30, unit="s", only={"mode": ["toggle", "loop", "hold"]}),
    ]

    def __init__(self, *args):
        super().__init__(*args)
        self.show(marks=speaker_marks(self.app, self.settings["speaker"]), repeats=self.settings["mode"] in ("loop", "hold", "music") or None)

    async def shown(self):
        """Get short sounds ready, so that even the first press is heard at once."""
        for file in self.settings["files"]:
            try:
                path = library.full_path(file)
                if await asyncio.to_thread(library.seconds, path) <= PREPARE_S:  # long ones would fill the memory
                    await self.app.player.clips.get(path)
            except UserError:
                pass  # said when it's pressed

    async def press(self):
        s, player = self.settings, self.app.player
        mode = "shot" if s["mode"] == "hold" and not self.key else s["mode"]  # in a macro nothing ever lets go
        music = mode in ("music", "track")
        if mode in ("toggle", "loop", "music", "track") and player.playing(self.owner):
            self._stop()
            return
        if music:
            player.stop_all(MUSIC_FADE_MS, group="music")
        loops = mode in ("loop", "hold", "music")
        label = (self.key.base["label"] if self.key else "") or s["files"][0].rpartition("/")[2].rpartition(".")[0]
        job = player.job(self.owner, label, s["speaker"], loops, "music" if music else None)
        await player.play(job, s["files"], loops, s["volume"], fade_ms=MUSIC_FADE_MS if music else 0, start_s=s["startAt"])

    def _stop(self):
        fade = MUSIC_FADE_MS if self.settings["mode"] in ("music", "track") else self.settings["fade"] * 1000
        self.app.player.stop_all(fade, owner=self.owner)

    async def release(self):
        if self.settings["mode"] == "hold":
            self._stop()


class Scene(Action):
    id, name, category, icon, color = "scene", "Play a scene", "Sound", "scene", "#5DADE2"
    description = "Starts several sounds together, for example rain, wind and now and then thunder. Press again to stop them all."
    fields = [
        Field("layers", "list", "Sound", required=True, fields=[
            Field("files", "sounds", "Sound", required=True),
            Field("loop", "bool", "Repeat without a pause", True),
            Field("at", "number", "Start after", 0, min=0, max=86400, unit="s"),
            Field("every", "number", "Play again after at least", 0, min=0, max=86400, unit="s", help="0 = play it once", only={"loop": [False]}),
            Field("everyMax", "number", "... and at most", 0, min=0, max=86400, unit="s", only={"loop": [False]}),
            Field("speaker", "speaker", "Speaker"),
            Field("volume", "number", "Volume", 80, min=0, max=100, unit="%"),
        ]),
        Field("fade", "number", "Fade out", 1.5, min=0, max=30, unit="s"),
    ]

    async def press(self):
        player = self.app.player
        if player.playing(self.owner):
            player.stop_all(self.settings["fade"] * 1000, owner=self.owner)
            return
        layers = self.settings["layers"]
        speakers = list(dict.fromkeys(n for layer in layers for n in player.pick(layer["speaker"])))
        job = player.job(self.owner, (self.key.base["label"] if self.key else "") or "Scene", speakers, loop=True)
        for layer in layers:
            player.run(job, self._layer(job, layer))

    async def _layer(self, job, layer):
        try:
            await asyncio.sleep(layer["at"])
            while True:
                length = await self.app.player.play(job, layer["files"], layer["loop"], layer["volume"], speaker=layer["speaker"])
                if layer["loop"] or not layer["every"]:
                    return
                await asyncio.sleep((length or 0) + random.uniform(layer["every"], max(layer["every"], layer["everyMax"])))
        except Exception as e:
            self.app.failed(self, e)


class StopSounds(Action):
    id, name, category, icon, color = "stop-sounds", "Stop all sounds", "Sound", "stop", "#D93025"
    description = "Fades out everything that is playing, on every speaker."
    fields = [Field("fade", "number", "Fade out", 0.8, min=0, max=30, unit="s")]

    async def press(self):
        self.app.stop_sounds(self.settings["fade"] * 1000)


class Volume(Action):
    id, name, category, icon, color = "volume", "Speaker volume", "Sound", "volume-up", "#1ABC9C"
    description = "Turns a speaker up or down, or sets it to a fixed volume."
    fields = [
        Field("change", "choice", "Do what", options=[("up", "Louder"), ("down", "Quieter"), ("set", "Set to")]),
        Field("amount", "number", "Volume", 5, min=0, max=100, unit="%"),
        Field("speaker", "speaker", "Speaker"),
    ]

    async def press(self):
        app, s = self.app, self.settings
        speakers, local, shown = {n: dict(v) for n, v in app.cfg["speakers"].items()}, app.cfg["localVolume"], 0
        for name in app.player.pick(s["speaker"]):
            now = local if name == "local" else speakers[name]["volume"]
            shown = {"set": s["amount"], "up": now + s["amount"], "down": now - s["amount"]}[s["change"]]
            shown = round(min(max(shown, 0), 100))
            if name == "local":
                local = shown
            else:
                speakers[name]["volume"] = shown
        app.save_config(speakers=speakers, localVolume=local)
        self.show(text=f"{shown}%")
        self.start(self._forget())

    async def _forget(self):
        await asyncio.sleep(1.5)
        self.show(text=None)


class Stopwatch(Action):
    id, name, category, icon, color, step = "stopwatch", "Stopwatch", "Information", "clock", "#E67E22", False
    description = "Press to start, press again to pause. Hold it for a second to set it back to zero."
    fields = []

    def __init__(self, *args):
        super().__init__(*args)
        self.before, self.since, self.running, self.holding = 0, None, None, None  # seconds before the last pause, and when it went on

    async def press(self):
        self.holding = self.start(self._zero())
        if self.since is None:
            self.since, self.running = time.monotonic(), self.start(self._run())
        else:
            self.running.cancel()
            self.before, self.since = self.before + time.monotonic() - self.since, None
            self.show(text=Timer.clock(int(self.before)), note="Paused", on=None)

    async def release(self):
        if self.holding:
            self.holding.cancel()

    async def _zero(self):
        await asyncio.sleep(1)
        if self.running:
            self.running.cancel()
        self.before, self.since = 0, None
        self.show(text=None, note=None, on=None)

    async def _run(self):
        while True:
            passed = self.before + time.monotonic() - self.since
            self.show(text=Timer.clock(int(passed)), note=None, on=True)
            await asyncio.sleep(1.005 - passed % 1)


class Timer(Action):
    id, name, category, icon, color = "timer", "Timer", "Sound", "clock", "#E74C3C"
    description = "Counts down on the key and can play a sound at zero. Press again to stop it, or to pause it and go on."
    fields = [
        Field("minutes", "number", "Minutes", 5, min=0, max=999),
        Field("seconds", "number", "Seconds", 0, min=0, max=59),
        Field("pressAgain", "choice", "Pressing it again", options=(("reset", "Stops it and puts it back"), ("pause", "Pauses it; the next press goes on")),
              help="Paused: hold the key for a second to put it back to the start"),
        Field("end", "sounds", "Sound at zero"),
        Field("during", "sounds", "Sound while it runs", help="For example a ticking clock, or a recorded countdown"),
        Field("zeroAt", "number", "That sound reaches zero at", 0, min=0, max=86400, unit="s",
              help="For a recorded countdown: the second in the recording where it says zero. The timer lines it up. 0 = just repeat the sound"),
        Field("speaker", "speaker", "Speaker"),
        Field("volume", "number", "Volume", 80, min=0, max=100, unit="%"),
    ]

    @classmethod
    def check(cls, settings):
        if settings["minutes"] * 60 + settings["seconds"] < 1:
            raise UserError("the timer needs at least one second.")

    def __init__(self, *args):
        super().__init__(*args)
        self.total, self.running = round(self.settings["minutes"] * 60 + self.settings["seconds"]), None
        self.zero, self.left = None, None  # when it reaches zero, and what was left of it when it was paused
        self.holding = None

    @staticmethod
    def clock(seconds):
        hours, rest = divmod(seconds, 3600)
        return f"{hours}:{rest // 60:02}:{rest % 60:02}" if hours else f"{rest // 60}:{rest % 60:02}"

    async def press(self):
        pause = self.settings["pressAgain"] == "pause"
        if pause and self.key:  # as on the stopwatch: holding it puts a paused countdown back to the start
            self.holding = self.start(self._zero())
        if self.running and not self.running.done():
            self.running.cancel()
            self.app.player.stop_all(300, owner=self.owner)
            left = (self.zero or 0) - time.monotonic()
            if pause and left > 0:
                self.left = left
                self.show(text=self.clock(int(left + 0.999)), note="Paused", on=None, progress=left / self.total)
            else:
                self.left = None
                self._reset()
        else:
            self.running = self.start(self._run())

    async def release(self):
        if self.holding:
            self.holding.cancel()
            self.holding = None

    async def _zero(self):
        await asyncio.sleep(1)
        if self.running and not self.running.done():
            self.running.cancel()
            self.app.player.stop_all(300, owner=self.owner)
        self.left, self.zero = None, None
        self._reset()

    def close(self):
        if self.running and not self.running.done():  # without the countdown nothing would end its sound
            self.app.player.stop_all(300, owner=self.owner)
        super().close()

    def _label(self):
        return (self.key.base["label"] if self.key else "") or "Timer"

    def _reset(self):
        self.show(text=None, note=None, on=None, progress=None)

    async def _run(self):
        s, player = self.settings, self.app.player
        total, self.left = self.left or self.total, None  # what is left of a paused one, or the whole time
        self.zero = zero = time.monotonic() + total
        if s["during"]:
            self.start(self._accompany(total))
        while (left := zero - time.monotonic()) > 0:
            whole = int(left + 0.999)
            self.show(text=self.clock(whole), note=None, on=True, progress=left / self.total)
            await asyncio.sleep(max(left - (whole - 1), 0.01))
        self.zero = None
        self.show(text="0:00", progress=0)
        if s["during"] and not s["zeroAt"]:
            player.stop_all(300, owner=self.owner)
        if s["end"]:  # in the background: a speaker that is slow or gone mustn't hold up the clock
            self.start(player.play(player.job(self.owner, self._label(), s["speaker"]), s["end"], volume=s["volume"]))
        for flash in range(6):
            self.show(on=flash % 2 == 1)
            await asyncio.sleep(0.5)
        self._reset()

    async def _accompany(self, total):
        s, player = self.settings, self.app.player
        job = player.job(self.owner, self._label(), s["speaker"], loop=not s["zeroAt"])
        if not s["zeroAt"]:
            await player.play(job, s["during"], loop=True, volume=s["volume"])
            return
        early = s["zeroAt"] - total  # how much of the recording to skip, so that it says zero at zero
        if early < 0:
            player.run(job, asyncio.sleep(-early))  # keeps the job alive, so stopping the timer also stops this
            await asyncio.sleep(-early)
        await player.play(job, s["during"], volume=s["volume"], start_s=max(early, 0))  # does nothing if the job was stopped
