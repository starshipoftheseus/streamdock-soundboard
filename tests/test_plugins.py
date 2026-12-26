"""Plug-ins are found, a broken one doesn't take the others with it, and the dice example works."""
import asyncio
import sys
from types import SimpleNamespace

import pytest

from soundboard import PLUGINS, UserError, plugins
from soundboard.action import Context

GOOD = """
from soundboard.action import Action


class Hello(Action):
    id = "hello"
    name = "Hello"
"""


def add(folder, name, code):
    (folder / name).mkdir()
    (folder / name / "plugin.py").write_text(code, encoding="utf-8")


@pytest.fixture
def real_plugins(monkeypatch):
    monkeypatch.setattr(plugins, "PLUGINS", PLUGINS)
    return plugins.load()


@pytest.fixture
def dice(real_plugins):
    return real_plugins[0]["dice.roll"]


def test_the_dice_plugin_is_found(real_plugins):
    actions, problems = real_plugins
    assert not [p for p in problems if p["plugin"] == "dice"]
    described = actions["dice.roll"].describe()
    assert [f["name"] for f in described["fields"]] == ["dice", "sides"]
    assert described["step"] is False


def test_a_broken_plugin_does_not_stop_the_others(monkeypatch, tmp_path):
    folder = tmp_path / "some-plugins"
    folder.mkdir()
    add(folder, "good", GOOD)
    add(folder, "typo", "def broken(:\n")
    add(folder, "empty", "x = 1\n")
    add(folder, "quits", "raise SystemExit('bye')\n")
    add(folder, "Bad Name", GOOD)
    monkeypatch.setattr(plugins, "PLUGINS", folder)
    actions, problems = plugins.load()
    assert "good.hello" in actions
    assert sorted(p["plugin"] for p in problems) == ["Bad Name", "empty", "quits", "typo"]
    assert all(p["message"] for p in problems)


@pytest.mark.parametrize("settings", [{"dice": 4}, {"dice": 0}, {"sides": 1}, {"colour": "red"}])
def test_dice_settings_are_checked(dice, settings):
    with pytest.raises(UserError):
        Context({dice.id: dice}).check({"action": dice.id, "settings": settings})


def roll(dice, monkeypatch, settings, presses=1):
    """Press the key and return everything it showed, without really waiting."""
    real_sleep = asyncio.sleep

    async def no_wait(_seconds):
        await real_sleep(0)

    monkeypatch.setattr(sys.modules[dice.__module__], "asyncio", SimpleNamespace(sleep=no_wait))
    shown, failures = [], []
    key = SimpleNamespace(show=lambda **look: shown.append(look))
    app = SimpleNamespace(tasks=set(), failed=lambda _action, error: failures.append(error))
    _kind, complete = Context({dice.id: dice}).check({"action": dice.id, "settings": settings})

    async def go():
        action = dice(complete, app, None, key)
        for _ in range(presses):
            await action.press()
        await action.rolling

    asyncio.run(go())
    assert not failures
    return shown


def test_dice_roll_and_then_reset(dice, monkeypatch):
    shown = roll(dice, monkeypatch, {"dice": 3, "sides": 4})
    *throws, last = shown
    assert last == {"text": None, "note": None, "on": None}
    for look in throws:
        numbers = [int(n) for n in look["note"].split(" + ")]
        assert len(numbers) == 3 and all(1 <= n <= 4 for n in numbers)
        assert look["text"] == str(sum(numbers))
    assert throws[-1]["on"] is True


def test_one_die_needs_no_sum_and_a_second_press_starts_over(dice, monkeypatch):
    shown = roll(dice, monkeypatch, {}, presses=2)
    assert all(look["note"] is None for look in shown)
    assert sum(look.get("on") is True for look in shown) == 1


def test_the_first_example_in_the_guide_loads(monkeypatch, tmp_path):
    guide = (PLUGINS.parent / "docs" / "PLUGINS.md").read_text(encoding="utf-8")
    example = guide.split("```python\n", 1)[1].split("```", 1)[0]
    folder = tmp_path / "guide-plugins"
    folder.mkdir()
    add(folder, "hello", example)
    monkeypatch.setattr(plugins, "PLUGINS", folder)
    actions, problems = plugins.load()
    assert not problems and actions["hello.greet"].describe()["name"] == "Say hello"
