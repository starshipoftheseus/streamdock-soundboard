"""All speakers together, and what is playing on them."""
import asyncio
import itertools
import logging
import random
import time

from . import UserError, library
from .airplay import AddressBook, Speaker
from .local import LocalSpeaker
from .mixer import CONNECT_TIMEOUT_S, RATE, ClipCache, Voice, chime

log = logging.getLogger("speakers")


class Job:
    """One press's worth of sound: a single sound, or a scene with many. Lives until everything in it has ended."""

    numbers = itertools.count(1)

    def __init__(self, owner, label, speakers, loop=False, group=None):
        self.id, self.owner, self.label, self.speakers = str(next(self.numbers)), owner, label, speakers
        self.loop, self.group, self.seconds = loop, group, None
        self.voices, self.starting, self.stopped, self.tasks = set(), 0, False, set()


class Player:
    def __init__(self, cfg):
        self.clips = ClipCache()
        self.addresses = AddressBook()
        self.speakers = {"local": LocalSpeaker(cfg["localVolume"])}
        self.jobs = {}
        self._last_random = None  # so that "random" moves about instead of staying where it was
        self._voice_ids = itertools.count(1)
        self.configure(cfg)

    def configure(self, cfg):
        """Take over new settings. Speakers whose settings didn't change keep playing."""
        self.cfg, self.idle_s = cfg, cfg["idleMinutes"] * 60
        self.speakers["local"].volume = cfg["localVolume"]
        for name in [n for n in self.speakers if n != "local" and n not in cfg["speakers"]]:
            asyncio.ensure_future(self.speakers.pop(name).shut_down())
        for name, s in cfg["speakers"].items():
            speaker, latency = self.speakers.get(name), s.get("latencyMs", cfg["latencyMs"])
            if not speaker:
                speaker = self.speakers[name] = Speaker(name, s["volume"], latency, self.addresses)
            elif speaker.volume != s["volume"]:
                asyncio.ensure_future(self.set_volume(name, s["volume"]))
            if speaker.latency_ms != latency:
                speaker.latency_ms = latency
                speaker.close_stream()  # the buffer size is fixed for as long as a stream lasts
            speaker.always_on = not self.idle_s
            if speaker.always_on:
                speaker.connect()

    async def set_volume(self, name, volume):
        try:
            await self.speakers[name].set_volume(volume)
        except Exception as e:  # the speaker may be gone; it gets the new volume when it's back
            log.info("%s: couldn't set the volume now (%s)", name, e)

    # -- which speakers
    def pick(self, wanted):
        """Speaker names for a speaker setting: default, local, random, all, a name or a list of names."""
        real = [n for n in self.speakers if n != "local"]
        if wanted in (None, "", [], "default"):
            wanted = self.cfg["defaultSpeaker"]
        if wanted == "all":
            return real or ["local"]
        if wanted == "random":
            if not real:
                return ["local"]
            # never the same speaker twice in a row: footsteps in the next room are heard, the same room twice are not
            self._last_random = random.choice([n for n in real if n != self._last_random] or real)
            return [self._last_random]
        names = []
        for name in wanted if isinstance(wanted, list) else [wanted]:
            names += self.pick(name) if name in ("default", "random", "all") else [name]
        if unknown := [n for n in names if not isinstance(n, str) or n not in self.speakers]:
            raise UserError(f"There is no speaker called {', '.join(map(str, unknown))}. Yours: {', '.join(real) or 'none yet'}.")
        return list(dict.fromkeys(names))

    # -- starting and stopping
    def job(self, owner, label="", speaker="default", loop=False, group=None):
        job = Job(owner, label, self.pick(speaker), loop, group)
        self.jobs[job.id] = job
        return job

    async def play(self, job, files, loop=False, volume=80, fade_ms=0, start_s=0.0, speaker=None):
        """Add a sound to a job. Returns its length once a speaker is playing it, or None if it was stopped before that."""
        path = library.full_path(random.choice(files))
        names = self.pick(speaker) if speaker else job.speakers
        job.starting += 1
        try:
            samples = await self.clips.get(path)
            if job.stopped:
                return None
            job.seconds = job.seconds or len(samples) / RATE
            started = await self._start(job, names, lambda _name: Voice(samples, loop, volume / 100, fade_ms, start_s))
        finally:
            job.starting -= 1
        return len(samples) / RATE if started else None

    async def _start(self, job, names, make_voice):
        """Hand the sound to the speakers and wait until one plays it, unless it's stopped in the meantime."""
        speakers = [self.speakers[n] for n in names if n in self.speakers]
        vid = next(self._voice_ids)
        job.voices.add(vid)
        for sp in speakers:
            sp.play(vid, make_voice(sp.name))
        deadline = time.monotonic() + CONNECT_TIMEOUT_S
        while not job.stopped and not any(sp.ready.is_set() for sp in speakers):
            if time.monotonic() > deadline or all(sp.state.startswith("error") for sp in speakers):
                for sp in speakers:
                    sp.voices.pop(vid, None)
                raise UserError("; ".join(f"{sp.name}: {sp.state.removeprefix('error: ')}" for sp in speakers) or "That speaker was removed.")
            await asyncio.sleep(0.05)
        return not job.stopped

    def run(self, job, work):
        """Run a coroutine as part of a job, e.g. one layer of a scene."""
        task = asyncio.ensure_future(work)
        job.tasks.add(task)
        task.add_done_callback(job.tasks.discard)
        return task

    def stop(self, job, fade_ms=300):
        job.stopped = True
        for task in list(job.tasks):
            task.cancel()
        for vid in job.voices:
            for sp in self.speakers.values():
                sp.stop(vid, fade_ms)

    def stop_all(self, fade_ms=800, group=None, owner=None):
        for job in list(self.jobs.values()):
            if (group is None or job.group == group) and (owner is None or job.owner == owner):
                self.stop(job, fade_ms)

    # -- what's going on
    def alive(self, job):
        return bool(job.starting or job.tasks or any(vid in sp.voices for vid in job.voices for sp in self.speakers.values()))

    def tidy(self):
        """Forget what has ended."""
        for job in [j for j in self.jobs.values() if not self.alive(j)]:
            del self.jobs[job.id]

    def playing(self, owner=None):
        """Jobs that are playing and not fading out."""
        return [j for j in self.jobs.values() if not j.stopped and self.alive(j) and (owner is None or j.owner == owner)]

    def busy_owners(self):
        return {j.owner for j in self.playing()}

    def status(self):
        return {n: {"state": sp.state, "volume": sp.volume, "latencyMs": sp.latency_ms} for n, sp in self.speakers.items()}

    async def test(self, wanted=None):
        """Ding: once on the first speaker, twice on the second, and so on."""
        order = [n for n in self.speakers if n != "local"] or ["local"]
        names = self.pick(wanted) if wanted else order
        dings = {n: order.index(n) + 1 if n in order else 1 for n in names}
        job = self.job("test", "Test", names)
        results = await asyncio.gather(*(self._start(job, [n], lambda name: Voice(chime(dings[name]), gain=0.8)) for n in names), return_exceptions=True)
        if errors := [str(r) for r in results if isinstance(r, Exception)]:
            raise UserError("; ".join(errors))
        return dings

    async def housekeeping(self):
        while True:
            await asyncio.sleep(10)
            for sp in list(self.speakers.values()):
                sp.close_if_idle(self.idle_s)
                if getattr(sp, "lost_packets", 0) > 20:
                    log.warning("%s: %d packets were lost and sent again in 10 s. If it cuts out, raise its latencyMs", sp.name, sp.lost_packets)
                sp.lost_packets = 0

    async def shut_down(self):
        for job in list(self.jobs.values()):
            self.stop(job, 0)
        await asyncio.gather(*(sp.shut_down() for sp in self.speakers.values()))
