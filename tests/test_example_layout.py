"""The layout a new user starts with: it must work everywhere and do nothing surprising."""
import pytest

from soundboard import ICONS, PLUGINS, SOUNDS, layout, library, plugins


@pytest.fixture
def example(monkeypatch):
    """(the layout, the actions), read from the real folders."""
    for module, name, folder in ((library, "SOUNDS", SOUNDS), (library, "ICONS", ICONS), (plugins, "PLUGINS", PLUGINS)):
        monkeypatch.setattr(module, name, folder)
    layout.add_example()
    return layout.load("example"), plugins.load()[0]


def places(data):
    return (key for _page, _position, key in layout.places(data))


def inside(value):
    """Every object in the layout, also the steps of macros and the layers of scenes."""
    if isinstance(value, dict):
        yield value
    for child in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
        yield from inside(child)


def test_every_key_works_without_any_speaker(example):
    data, actions = example
    assert layout.problems(data, actions, speakers=[]) == []


def test_pages(example):
    data, _actions = example
    assert layout.main_pages(data) == ["Ambience", "Effects", "PC"] and layout.folders(data) == ["Doors", "Dice"]
    for page in data["pages"]:  # every page and folder has a way on
        shown = layout.on_page(data, page)
        assert any(key["action"] == "page" for _place, key in shown.values()), page["name"]


def test_page_buttons_and_stop_all_are_on_every_page(example):
    data, _actions = example
    every = data["everyPage"]
    assert [layout.goes_to(every[n]) for n in ("14", "15")] == ["previous", "next"]
    assert not any("label" in every[n] for n in ("14", "15"))  # so they show the page's name
    assert every["13"]["action"] == "stop-sounds"
    for page in data["pages"]:
        own = page["keys"]
        assert not any(key["action"] in ("stop-sounds", "page") for key in own.values()), page["name"]
        assert layout.on_page(data, page)["13"][1]["action"] == ("deck-off" if page["name"] == "PC" else "stop-sounds")


def test_the_folder_has_a_key_and_a_way_back(example):
    data, _actions = example
    openers = [key for key in places(data) if key["action"] == "folder"]
    assert [key["settings"]["page"] for key in openers] == ["Dice", "Doors"] and all(key["icon"] for key in openers)
    doors = next(p for p in data["pages"] if p["name"] == "Doors")
    assert layout.on_page(data, doors)["15"][1] == layout.BACK


def test_labels_are_short(example):
    for key in places(example[0]):
        label = key.get("label", "")
        assert len(label.split()) <= 2 and len(label) <= 12, label


def test_shows_what_the_deck_can_do(example):
    used = {item["action"] for item in inside(example[0]) if "action" in item}
    assert used >= {"sound", "scene", "timer", "macro", "media", "open", "page", "folder", "stop-sounds", "dice.roll"}


def test_nothing_harmful_and_nobody_elses_speakers(example):
    for item in inside(example[0]):
        assert item.get("speaker", "default") == "default"
        assert item.get("action") not in ("command", "web-request", "type")
        if "target" in item:
            assert item["target"] == "https://www.python.org"
        for name in ("files", "during", "end"):
            assert all(file.startswith("demo/") for file in item.get(name, []))


def test_the_countdown_lines_up_with_its_recording(example):
    timers = [k["settings"] for k in places(example[0]) if k["action"] == "timer" and "during" in k["settings"]]
    assert timers and all(t["zeroAt"] == 30 for t in timers)
    assert library.seconds(SOUNDS / "demo" / "countdown.wav") == pytest.approx(33, abs=0.1)
