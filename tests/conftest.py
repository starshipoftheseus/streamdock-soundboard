"""Shared set-up. No test may reach the network, a speaker, the deck, the keyboard or the real user files."""
import asyncio
import os
import socket
import sys
import time
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update(SOUNDBOARD_NO_DECK="1", SOUNDBOARD_SILENT="1", SOUNDBOARD_NO_TRAY="1")

import pyatv  # noqa: E402

from soundboard import airplay, board, config, hid, layout, library, media, pack, pcsound, player, plugins, server, windows, winput  # noqa: E402

TOKEN = "test-token-0123456789"


def make_wav(path, seconds=0.2, rate=44100, value=1000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(np.full(int(rate * seconds) * 2, value, dtype=np.int16).tobytes())
    return path


def make_config(**changes):
    raw = {"token": TOKEN, "speakers": {"Kitchen": {"volume": 40}, "Office": {"volume": 30}},
           "defaultSpeaker": "Kitchen", **changes}
    return config.check(raw)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Point every folder at tmp_path and make anything that leaves this process fail the test."""
    real_calls = []

    def forbidden(name):
        def call(*_args, **_kwargs):
            real_calls.append(name)  # recorded too, because the code under test catches exceptions
            raise AssertionError(f"a test reached the real {name}")
        return call

    monkeypatch.setattr(pyatv, "scan", forbidden("pyatv.scan"))
    monkeypatch.setattr(pyatv, "connect", forbidden("pyatv.connect"))
    monkeypatch.setattr(hid, "open_first", forbidden("deck"))
    monkeypatch.setattr(winput, "_send", forbidden("keyboard"))
    monkeypatch.setattr(winput._user32, "SetCursorPos", forbidden("mouse"), raising=False)
    monkeypatch.setattr(pcsound, "_find", forbidden("volume mixer"))
    monkeypatch.setattr(media, "_players", forbidden("media controls"))
    monkeypatch.setattr(windows, "windows_of", forbidden("other programs' windows"))
    monkeypatch.setattr(os, "startfile", forbidden("startfile"))
    monkeypatch.setattr(board, "program_in_front", lambda: "")  # not whatever the person at this PC is doing

    monkeypatch.setattr(windows, "programs", lambda: [])
    monkeypatch.setattr(windows, "_write_shortcut", forbidden("Start menu"))
    monkeypatch.setattr(windows, "AUTOSTART", tmp_path / "startup.lnk")
    monkeypatch.setattr(windows, "MENU_ENTRY", tmp_path / "menu.lnk")
    monkeypatch.setattr(windows, "CACHE", tmp_path / "cache")

    for folder in ("sounds", "icons", "layouts", "plugins"):
        (tmp_path / folder).mkdir()
    monkeypatch.setattr(library, "SOUNDS", tmp_path / "sounds")
    monkeypatch.setattr(library, "ICONS", tmp_path / "icons")
    monkeypatch.setattr(server, "ICONS", tmp_path / "icons")
    monkeypatch.setattr(server, "SOUNDS", tmp_path / "sounds")
    monkeypatch.setattr(server, "LOGS", tmp_path / "logs")
    monkeypatch.setattr(server, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(pack, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(layout, "LAYOUTS", tmp_path / "layouts")
    monkeypatch.setattr(plugins, "PLUGINS", tmp_path / "plugins")  # tests of the real ones point it back
    monkeypatch.setattr(config, "FILE", tmp_path / "config.json")
    monkeypatch.setattr(airplay.AddressBook.__init__, "__defaults__", (tmp_path / "cache" / "speakers.json",))
    for icon in ("speaker", "rain"):
        Image.new("RGBA", (96, 96), "white").save(tmp_path / "icons" / f"{icon}.png")
    yield
    assert not real_calls


@pytest.fixture
def sounds(tmp_path):
    make_wav(tmp_path / "sounds" / "ding.wav")
    return tmp_path / "sounds"


# ---- pretend speakers and deck ------------------------------------------------------------------------------------
class FakeSpeaker:
    """A speaker that is connected the moment something is played on it. Nothing is ever heard."""

    def __init__(self, name, volume=40, latency_ms=500, addresses=None):
        self.name, self.volume, self.latency_ms = name, volume, latency_ms
        self.voices, self.state, self.ready = {}, "idle", asyncio.Event()
        self.played, self.stops, self.closed_streams, self.shut = [], [], 0, False
        self.always_on, self.lost_packets = False, 0

    def play(self, vid, voice):
        self.voices[vid] = voice
        self.played.append(voice)
        self.connect()

    def connect(self):
        self.state = "streaming"
        self.ready.set()

    def stop(self, vid, fade_ms):
        if vid in self.voices:
            self.stops.append((vid, fade_ms))
            del self.voices[vid]

    async def set_volume(self, volume):
        self.volume = volume

    def close_stream(self):
        self.closed_streams += 1

    def close_if_idle(self, _idle_s=None):
        pass

    async def shut_down(self):
        self.shut = True
        self.voices.clear()


class FakeLocal(FakeSpeaker):
    def __init__(self, volume=100):
        super().__init__("local", volume, 60)


@pytest.fixture
def speakers(monkeypatch):
    """The Player uses FakeSpeakers."""
    monkeypatch.setattr(player, "Speaker", FakeSpeaker)
    monkeypatch.setattr(player, "LocalSpeaker", FakeLocal)


class StubDeck:
    """What the board sees of the deck."""

    def __init__(self):
        self.on_key = self.on_change = None
        self.off, self.brightness, self.pictures, self.stopped = False, None, {}, False
        self.connected, self.name, self.problem = True, "Test deck", None

    def start(self):
        pass

    def stop(self):
        self.stopped = True

    def set_off(self, off):
        self.off = off

    def set_brightness(self, percent):
        self.brightness = percent

    def set_picture(self, position, image):
        self.pictures[position] = image


def key(action, label="", **settings):
    """A key for a layout file."""
    return {"action": action, **({"label": label} if label else {}), "settings": settings}


def pages(*keys_per_page, side=None, apps=None):
    """A layout: pages("Main" keys, "Two" keys ...). Page names are Main, Two, Three."""
    names = ("Main", "Two", "Three")
    data = {"pages": [{"name": names[n], "keys": keys} for n, keys in enumerate(keys_per_page or ({},))],
            "side": side or {}}
    for name, programs in (apps or {}).items():
        next(p for p in data["pages"] if p["name"] == name)["apps"] = programs
    return data


def page(name, keys=None, **more):
    return {"name": name, "keys": keys or {}, **more}


def folder(name, keys=None, **more):
    return page(name, keys, folder=True, **more)


def opens(name, show="icon", **looks):
    """A key that opens a folder."""
    return {"action": "folder", **looks, "settings": {"page": name, "show": show}}


async def make_board(data, cfg=None, deck=None):
    """A Board showing `data`, without its background loops."""
    cfg = cfg or make_config(layout="test")
    layout.save(layout.spelled(cfg["layout"]), data)
    return board.Board(cfg, player.Player(cfg), deck or StubDeck())


async def until(condition, seconds=2):
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "it never happened"
        await asyncio.sleep(0.005)


async def settle(turns=20):
    """Let everything that is ready to run, run."""
    for _ in range(turns):
        await asyncio.sleep(0)


def run_board(scenario, data, cfg=None, deck=None):
    """Run `scenario(board)` on a board and shut everything down afterwards."""
    async def main():
        made = await make_board(data, cfg, deck)
        try:
            await asyncio.wait_for(scenario(made), 10)
        finally:
            await made.stop()

    asyncio.run(main())


class VirtualTime:
    """Stands in for `asyncio` and `time` in a module, so that minutes pass at once and in the right order."""

    def __init__(self):
        self.now, self.sleepers = 1000.0, []

    def monotonic(self):
        return self.now

    async def sleep(self, seconds):
        wake = asyncio.get_running_loop().create_future()
        self.sleepers.append((self.now + max(seconds, 0), len(self.sleepers), wake))
        await wake

    def __getattr__(self, name):  # anything else asyncio has
        return getattr(asyncio, name)

    async def advance(self, seconds):
        end = self.now + seconds
        await settle()
        while True:
            waiting = [s for s in self.sleepers if not s[2].done() and s[0] <= end + 1e-9]
            if not waiting:
                break
            when, _n, wake = min(waiting, key=lambda s: s[:2])
            self.now = max(self.now, when)
            wake.set_result(None)
            await settle()
        self.now = end
