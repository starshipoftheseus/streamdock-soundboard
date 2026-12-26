"""The clock and the PC load keys."""
import asyncio
import json
from datetime import datetime

import pytest

from soundboard import ROOT
from soundboard.action import Context, clean
from soundboard.actions import info


class FakeKey:
    def __init__(self):
        self.looks = []

    def show(self, **look):
        self.looks.append(look)


async def watch(kind, duration, **settings):
    key = FakeKey()
    action = kind(clean(kind.fields, settings, Context({})), None, None, key)
    task = asyncio.ensure_future(action.shown())
    await asyncio.sleep(duration)
    await action.press()  # does nothing harmful
    assert not task.done()
    task.cancel()
    return key.looks


def test_clock_look():
    afternoon = datetime(2026, 12, 26, 14, 3, 7)
    assert info.clock_look(afternoon) == ("14:03", "Sat 26 Dec")
    assert info.clock_look(afternoon, "12", True, False) == ("2:03:07", "PM")
    assert info.clock_look(afternoon, date=False) == ("14:03", None)
    assert info.clock_look(datetime(2026, 1, 5, 0, 0), "12") == ("12:00", "AM Mon 5 Jan")


def test_clock_shows_only_changes():
    looks = asyncio.run(watch(info.Clock, 0.3))
    assert 1 <= len(looks) <= 2 and set(looks[0]) == {"text", "note"}
    looks = asyncio.run(watch(info.Clock, 2.3, seconds=True))
    assert 3 <= len(looks) <= 4 and len({look["text"] for look in looks}) == len(looks)


def test_cpu_percent():
    assert info.cpu_percent((0, 0), (25, 100)) == 75
    assert info.cpu_percent((5, 5), (5, 5)) == 0


def test_real_readings():
    idle, total = info.cpu_times()
    assert 0 < idle <= total
    assert 0 <= info.memory_percent() <= 100


@pytest.mark.parametrize("what", ["cpu", "memory", "both"])
def test_system_shows(what):
    look = asyncio.run(watch(info.System, 0.8, what=what))[0]
    assert look["text"].startswith("RAM " if what == "memory" else "CPU ") and look["text"].endswith("%")
    assert (look["note"] or "").startswith("RAM ") == (what == "both")


@pytest.mark.parametrize("kind", [info.Clock, info.System], ids=lambda k: k.id)
def test_describe_and_defaults(kind):
    described = json.loads(json.dumps(kind.describe()))
    assert described["side"] and not described["step"] and described["category"] == "Information"
    assert (ROOT / "icons" / f"{kind.icon}.png").is_file()
    assert clean(kind.fields, {}, Context({})) == {f.name: f.default for f in kind.fields}
