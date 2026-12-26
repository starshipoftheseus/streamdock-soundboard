"""Plug-ins are found, a broken one doesn't take the others with it, and the dice example works."""
import asyncio
import random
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
    assert [f["name"] for f in described["fields"]][:3] == ["kind", "dice", "sides"]
    assert described["step"] is False and actions["dice.change"].step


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


@pytest.mark.parametrize("settings", [{"dice": 31}, {"dice": 0}, {"sides": 1}, {"colour": "red"}, {"kind": "magic"},
                                      {"dice": 2, "keep": "highest", "keepDice": 3}, {"kind": "pool", "sides": 4}])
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
    key = SimpleNamespace(show=lambda **look: shown.append(look), base={"label": "Dice"})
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
    assert last == {"text": None, "note": None, "color": None, "on": None}
    for look in throws:
        numbers = [int(n) for n in look["note"].split(" + ")]
        assert len(numbers) == 3 and all(1 <= n <= 4 for n in numbers)
        assert look["text"] == str(sum(numbers))
    assert throws[-1]["on"] is True


def test_one_die_needs_no_sum_and_a_second_press_starts_over(dice, monkeypatch):
    shown = roll(dice, monkeypatch, {}, presses=2)
    assert all(look["note"] is None for look in shown)
    assert sum(look.get("on") is True for look in shown) == 1


@pytest.mark.parametrize("settings, thrown, text, note, color", [
    ({"dice": 2, "sides": 20, "keep": "highest"}, [7, 15], "15", "of 7, 15", None),
    ({"dice": 2, "sides": 20, "keep": "lowest", "plus": 3}, [7, 15], "10", "of 7, 15 + 3", None),
    ({"dice": 4, "sides": 6, "keep": "highest", "keepDice": 3}, [1, 6, 3, 5], "14", "of 1, 6, 3, 5", None),
    ({"sides": 20, "plus": 5}, [20], "25", "Natural 20", "gold"), ({"sides": 20, "plus": -1}, [1], "0", "Natural 1", "red"),
    ({"dice": 3, "sides": 6, "plus": 2}, [1, 2, 3], "8", "1 + 2 + 3 + 2", None),
    ({"sides": 8, "plus": -2}, [5], "3", "5 - 2", None), ({"dice": 9, "sides": 6, "plus": 1}, [2] * 9, "19", "9d6+1", None),
    ({"kind": "hope-fear"}, [9, 4, 6], "13", "Hope 9, Fear 4", "gold"), ({"kind": "hope-fear", "plus": 2}, [3, 8, 6], "13", "Hope 3, Fear 8", "purple"),
    ({"kind": "hope-fear"}, [7, 7, 6], "14", "Critical! 7 = 7", "green"),
    ({"kind": "hope-fear", "extra": "advantage"}, [9, 4, 6], "19", "H 9, F 4 +6", "gold"),
    ({"kind": "hope-fear", "extra": "disadvantage"}, [4, 9, 6], "7", "H 4, F 9 -6", "purple"),
    ({"kind": "hope-fear", "extra": "advantage"}, [12, 12, 5], "29", "Crit 12, 12 +5", "green"),
    ({"kind": "pool", "dice": 5}, [6, 2, 6, 1, 4], "2", "6 6 4 2 1", "green"), ({"kind": "pool", "dice": 2}, [1, 5], "0", "5 1", "grey"),
    ({"kind": "pool", "dice": 8}, [6] * 8, "8", "of 8 dice", "green"),
    ({"kind": "pool", "dice": 2, "stress": 2}, [6, 1, 6, 2], "2", "6 6 2 1", "green"),  # that 1 isn't on a stress die
    ({"kind": "pool", "dice": 2, "stress": 2}, [6, 5, 1, 1], "1", "Stress: 1 (2x)", "red"),
    ({"kind": "pool", "dice": 3, "sides": 10, "success": 8}, [8, 10, 7], "2", "10 8 7", "green")])
def test_every_kind_of_roll(dice, monkeypatch, settings, thrown, text, note, color):
    numbers = iter(thrown * 5)  # four throws while it rolls, and the real one
    monkeypatch.setattr(random, "randint", lambda low, high: next(numbers))
    result = roll(dice, monkeypatch, settings)[-2]
    colors = {name: getattr(sys.modules[dice.__module__], name.upper()) for name in ("gold", "purple", "green", "red", "grey")}
    assert (result["text"], result["note"], result["color"]) == (text, note, colors.get(color))


def test_a_result_can_stay(dice, monkeypatch):
    assert roll(dice, monkeypatch, {"stay": 0})[-1]["on"] is True


def test_more_and_fewer_dice(real_plugins):
    actions, _problems = real_plugins
    context, shown = Context(actions), {}

    def key(name, label):
        return SimpleNamespace(base={"label": label}, show=lambda **look: shown.setdefault(name, {}).update(look))

    def make(kind, name, label="", /, **settings):
        return actions[kind](context.check({"action": kind, "settings": settings})[1], SimpleNamespace(tasks=set()), None, key(name, label))

    async def go():
        pool = make("dice.roll", "pool", "Fight", kind="pool", dice=5, stress=1, name="fight")
        make("dice.roll", "other", "Dice", kind="pool", dice=5)
        assert shown["pool"]["label"] == "Fight 5d6 +1" and "other" not in shown
        await make("dice.change", "more", roll="fight").press()
        assert shown["pool"]["label"] == "Fight 6d6 +1" and shown["more"] == {"text": "6", "note": "6d6 +1"}
        await make("dice.change", "stress", roll="fight", what="stress", amount=2).press()
        assert len(pool.numbers(pool.amount("dice"), 6)) == 6 and pool.amount("stress") == 3
        await make("dice.change", "fewer", roll="fight", change="down", amount=100).press()
        assert pool.amount("dice") == 1  # never none at all
        await make("dice.change", "more", roll="fight").press()
        assert pool.amount("dice") == 2  # and not still 99 below that
        await make("dice.change", "back", roll="fight", change="reset").press()
        assert shown["pool"]["label"] == "Fight 5d6 +3"
        pool.close()
        with pytest.raises(UserError, match="no dice key with the name"):
            await make("dice.change", "more", roll="fight").press()

    asyncio.run(go())


def test_the_first_example_in_the_guide_loads(monkeypatch, tmp_path):
    guide = (PLUGINS.parent / "docs" / "PLUGINS.md").read_text(encoding="utf-8")
    example = guide.split("```python\n", 1)[1].split("```", 1)[0]
    folder = tmp_path / "guide-plugins"
    folder.mkdir()
    add(folder, "hello", example)
    monkeypatch.setattr(plugins, "PLUGINS", folder)
    actions, problems = plugins.load()
    assert not problems and actions["hello.greet"].describe()["name"] == "Say hello"
