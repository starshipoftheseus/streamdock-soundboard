"""Keys, typing, opening, commands and web requests. Nothing is really pressed or opened."""
import asyncio
import ctypes
import json
import os
import time

import pytest
from aiohttp import web

from soundboard import UserError, winput
from soundboard.action import Context, clean
from soundboard.actions import pc


@pytest.fixture(autouse=True)
def sent(monkeypatch):
    """Every event that would have gone to Windows, as (vk, scan, flags)."""
    events = []

    def fake(batch):
        events.extend((e.ki.wVk, e.ki.wScan, e.ki.dwFlags) for e in batch)
        return len(batch)

    monkeypatch.setattr(winput, "_send", fake)
    return events


@pytest.fixture
def opened(monkeypatch):
    calls = []
    monkeypatch.setattr(os, "startfile", lambda *a, **k: calls.append(("startfile", a[0], k)), raising=False)
    return calls


class FakeKey:
    def __init__(self):
        self.looks = []

    def show(self, **look):
        self.looks.append(look)


def make(kind, key=None, **settings):
    cleaned = Context({kind.id: kind}).check({"action": kind.id, "settings": settings})[1]
    return kind(cleaned, None, None, key)


def presses(events):
    return [(vk, "up" if flags & 2 else "down") for vk, _scan, flags in events]


def test_structure_sizes():
    pointer = ctypes.sizeof(ctypes.c_void_p)
    assert ctypes.sizeof(winput.INPUT) == (40 if pointer == 8 else 28)
    assert ctypes.sizeof(winput.MOUSEINPUT) == (32 if pointer == 8 else 24)
    assert ctypes.sizeof(winput.KEYBDINPUT) == (24 if pointer == 8 else 16)


@pytest.mark.parametrize("text, expected", [
    ("ctrl+shift+m", ["ctrl", "shift", "m"]), (" Ctrl + ALT + Del ", ["ctrl", "alt", "delete"]), ("ctrl", ["ctrl"]),
    ("altgr+e", ["ralt", "e"]), ("lctrl+rshift+f24", ["lctrl", "rshift", "f24"]), ("win+.", ["win", "period"]),
    ("ctrl+-", ["ctrl", "minus"]), ("ctrl+PLUS", ["ctrl", "plus"]), ("playpause", ["playpause"]), ("numpad7", ["numpad7"]),
])
def test_parse(text, expected):
    assert [k.name for k in winput.parse(text)] == expected


@pytest.mark.parametrize("text, message", [
    ("", "No keys"), ("ctrl+nope", '"nope"'), ("ctrl++", "plus"), ("ctrl+ctrl", "twice"),
    ("ctrl+a, ctrl+b", "one combination"), ("f25", "f1-f24"), (None, "No keys"),
])
def test_parse_mistakes(text, message):
    with pytest.raises(UserError, match=message):
        winput.parse(text)


def test_names_all_parse():
    assert all(winput.parse(name)[0].name == name for name in winput.names())
    assert all(winput.parse(alias) for alias in winput.ALIASES)


def test_tap_order_scan_codes_and_extended(sent):
    winput.tap(winput.parse("ctrl+shift+left"))
    assert presses(sent) == [(0x11, "down"), (0x10, "down"), (0x25, "down"), (0x25, "up"), (0x10, "up"), (0x11, "up")]
    assert all(scan for _vk, scan, _flags in sent)
    assert [bool(flags & 1) for _vk, _scan, flags in sent] == [False, False, True, True, False, False]


def test_refused_input_releases_and_explains(monkeypatch):
    batches = []
    monkeypatch.setattr(winput, "_send", lambda batch: batches.append(presses(
        [(e.ki.wVk, e.ki.wScan, e.ki.dwFlags) for e in batch])) or 0)
    with pytest.raises(UserError, match="administrator"):
        winput.down(winput.parse("ctrl+a"))
    assert batches[-1] == [(0x41, "up"), (0x11, "up")]


def test_type_text(sent, monkeypatch):
    winput.type_text("a\U0001F600\r\nb\tc")
    units = [(scan, bool(flags & 2)) for vk, scan, flags in sent if flags & 4]
    assert units[:6] == [(97, False), (97, True), (0xD83D, False), (0xD83D, True), (0xDE00, False), (0xDE00, True)]
    assert [vk for vk, _s, flags in sent if not flags & 4] == [0x0D, 0x0D, 0x09, 0x09]


def test_type_text_in_batches(monkeypatch):
    sizes = []
    monkeypatch.setattr(winput, "_send", lambda batch: sizes.append(len(batch)) or len(batch))
    winput.type_text("x" * 70)
    assert sizes == [64, 64, 12]


def test_hotkey_hold(sent):
    key = make(pc.Hotkey, FakeKey(), keys="ctrl+m", hold=True)
    asyncio.run(key.press())
    assert presses(sent) == [(0x11, "down"), (0x4D, "down")]
    asyncio.run(key.release())
    assert presses(sent)[2:] == [(0x4D, "up"), (0x11, "up")]
    asyncio.run(key.release())
    assert len(sent) == 4


def test_hotkey_never_stays_stuck(sent):
    key = make(pc.Hotkey, FakeKey(), keys="shift", hold=True)
    asyncio.run(key.press())
    key.close()
    key.close()
    assert presses(sent) == [(0x10, "down"), (0x10, "up")]


def test_hotkey_hold_in_a_macro_just_taps(sent):
    asyncio.run(make(pc.Hotkey, None, keys="a", hold=True).press())
    assert presses(sent) == [(0x41, "down"), (0x41, "up")]


def test_type_and_media(sent):
    asyncio.run(make(pc.TypeText, text="hi", enter=True).press())
    assert [vk for vk, _s, flags in sent if not flags & 4] == [0x0D, 0x0D]
    sent.clear()
    for button in pc.MEDIA:
        asyncio.run(make(pc.Media, button=button).press())
    assert [vk for vk, _s, flags in sent if not flags & 2] == [0xB3, 0xB0, 0xB1, 0xB2, 0xAD, 0xAF, 0xAE]


@pytest.mark.parametrize("address", ["https://example.com/a%20b", "mailto:someone@example.com", "spotify:", "ms-settings:sound"])
def test_open_address(opened, address):
    asyncio.run(make(pc.Open, target=address).press())
    assert opened == [("startfile", address, {})]


def test_open_file_folder_and_variables(opened, tmp_path, monkeypatch):
    note = tmp_path / "a$b.txt"
    note.write_text("x")
    monkeypatch.setenv("DECKTEST", str(tmp_path))
    asyncio.run(make(pc.Open, target=r"%DECKTEST%\a$b.txt").press())
    asyncio.run(make(pc.Open, target=str(tmp_path)).press())
    assert [c[1] for c in opened] == [str(note), str(tmp_path)]


def test_open_program_with_arguments(opened, monkeypatch):
    calls = []
    monkeypatch.setattr(pc.subprocess, "Popen", lambda line, **k: calls.append(line))
    asyncio.run(make(pc.Open, target="cmd", arguments='/c echo "a b"').press())
    assert calls[0].lower().endswith('cmd.exe" /c echo "a b"') and not opened


def test_open_mistakes(opened, tmp_path):
    for settings, message in [({"target": str(tmp_path / "gone.txt")}, "There is no"),
                              ({"target": "gone.txt"}, "There is no"),
                              ({"target": "file:///C:/x"}, "path"),
                              ({"target": "https://example.com", "arguments": "-x"}, "programs"),
                              ({"target": str(tmp_path), "arguments": "-x"}, "programs")]:
        with pytest.raises(UserError, match=message):
            asyncio.run(make(pc.Open, **settings).press())
    assert not opened


def test_command_output():
    key = FakeKey()
    asyncio.run(make(pc.Command, key, command='echo "two words"& echo second', show="output").press())
    assert key.looks == [{"text": '"two words"\nsecond'}]


def test_command_without_output_shows_nothing():
    key = FakeKey()
    asyncio.run(make(pc.Command, key, command="echo hidden").press())
    assert not key.looks


@pytest.mark.parametrize("command, message", [("echo it broke& exit 3", "it broke"), ("exit 3", "code 3")])
def test_command_failure(command, message):
    with pytest.raises(UserError, match=message):
        asyncio.run(make(pc.Command, command=command).press())


def test_command_time_limit(monkeypatch):
    monkeypatch.setattr(pc, "COMMAND_SECONDS", 1)
    started = time.monotonic()
    with pytest.raises(UserError, match="stopped"):
        asyncio.run(make(pc.Command, command="ping -n 20 127.0.0.1", show="output").press())
    assert time.monotonic() - started < 10


def test_command_does_not_wait_for_what_it_leaves_running():
    started = time.monotonic()
    asyncio.run(make(pc.Command, command="start /b ping -n 4 127.0.0.1", show="output").press())
    assert time.monotonic() - started < 2.5


def test_command_window(monkeypatch):
    calls = []
    monkeypatch.setattr(pc.subprocess, "Popen", lambda line, **k: calls.append((line, k["creationflags"])))
    asyncio.run(make(pc.Command, command="dir", show="window").press())
    assert calls[0][0].endswith('/d /s /k "dir"') and calls[0][1] == pc.subprocess.CREATE_NEW_CONSOLE


def test_decode():
    assert pc.decode("café".encode()) == "café"
    assert pc.decode("café".encode("oem")) == "café"


async def with_server(work):
    seen = []

    async def handle(request):
        seen.append((request.method, request.headers.get("X-Test"), request.content_type, await request.text()))
        if request.path == "/fail":
            return web.Response(status=500)
        if request.path == "/slow":
            await asyncio.sleep(1)
        return web.Response(text="all\n  good " + "x" * 5000)

    app = web.Application()
    app.router.add_route("*", "/{name}", handle)
    runner = web.AppRunner(app, shutdown_timeout=0.1)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    try:
        await work(f"http://127.0.0.1:{runner.addresses[0][1]}")
    finally:
        await runner.cleanup()
    return seen


def test_web_request():
    key = FakeKey()

    async def work(base):
        await make(pc.WebRequest, key, method="POST", url=base + "/ok", headers="X-Test: yes\n",
                   body='{"a": 1}', show="reply").press()

    assert asyncio.run(with_server(work)) == [("POST", "yes", "application/json", '{"a": 1}')]
    assert key.looks[0]["text"].startswith("all good x") and len(key.looks[0]["text"]) == pc.REPLY_LENGTH


def test_web_request_failures(monkeypatch):
    monkeypatch.setattr(pc, "WEB_SECONDS", 0.3)

    async def work(base):
        for path, message in (("/fail", "500"), ("/slow", "didn't answer")):
            with pytest.raises(UserError, match=message):
                await make(pc.WebRequest, url=base + path).press()

    asyncio.run(with_server(work))


@pytest.mark.parametrize("settings", [{"url": "ftp://example.com"}, {"url": "example.com"}, {"url": "http://["},
                                      {"url": "http://example.com", "headers": "no colon"}])
def test_web_request_checks(settings):
    with pytest.raises(UserError):
        make(pc.WebRequest, **settings)


KINDS = [pc.Hotkey, pc.TypeText, pc.Media, pc.Open, pc.Command, pc.WebRequest]
NEEDS = {"hotkey": "Keys", "type": "Text", "open": "What to open", "command": "Command", "web-request": "Address"}


@pytest.mark.parametrize("kind", KINDS, ids=lambda k: k.id)
def test_describe_and_defaults(kind):
    described = json.loads(json.dumps(kind.describe()))
    assert described["category"] == "Keyboard and PC" and described["description"] and described["fields"]
    assert (pc.ROOT / "icons" / f"{kind.icon}.png").is_file()
    if kind.id in NEEDS:  # it can't guess these, and says which one is missing
        with pytest.raises(UserError, match=f"{NEEDS[kind.id]} is empty"):
            clean(kind.fields, {}, Context({}))
    else:
        assert clean(kind.fields, {}, Context({})) == {"button": "play-pause"}
