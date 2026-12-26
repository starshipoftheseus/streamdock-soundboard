"""The mouse, volumes of the PC, closing programs, kinds of presses, repeating, layouts, the stopwatch, places and weather,
pictures that move and how labels look."""
import asyncio
import io
from datetime import datetime, timezone

import pytest
from PIL import Image

from conftest import key, page, pages, run_board, settle, until
from soundboard import UserError, images, layout, library, pcsound, windows, winput
from soundboard.action import Context, clean
from soundboard.actions import deck, info, music, pc, sound

pytestmark = pytest.mark.usefixtures("speakers")


def make(kind, key=None, app=None, **settings):
    return kind(Context({kind.id: kind}).check({"action": kind.id, "settings": settings})[1], app, "me", key)


class Shown:
    def __init__(self):
        self.look = {}

    def show(self, **look):
        self.look.update(look)


# ---- mouse, volume, closing ---------------------------------------------------------------------------------------------
@pytest.fixture
def mouse(monkeypatch):
    did = []
    monkeypatch.setattr(winput, "_send", lambda events: did.extend((e.mi.dwFlags, ctypes_int(e.mi.mouseData)) for e in events) or len(events))
    monkeypatch.setattr(winput, "move_mouse", lambda x, y: did.append(("move", round(x), round(y))))
    monkeypatch.setattr(winput, "mouse_place", lambda: (10, 20))
    monkeypatch.setattr(winput.time, "sleep", lambda _s: None)
    monkeypatch.setattr(winput._user32, "GetSystemMetrics", lambda _n: 0)
    return did


def ctypes_int(value):
    return value - 2 ** 32 if value >= 2 ** 31 else value


@pytest.mark.parametrize("settings, expected", [
    ({}, [(2, 0), (4, 0)]), ({"what": "double"}, [(2, 0), (4, 0)] * 2), ({"button": "right", "where": "at", "x": -5, "y": 7}, [("move", -5, 7), (8, 0), (16, 0)]),
    ({"button": "forward"}, [(128, 2), (256, 2)]), ({"what": "move", "where": "at", "x": 3}, [("move", 3, 0)]),
    ({"what": "scroll"}, [(0x800, -360)]), ({"what": "scroll-side", "notches": 0.5}, [(0x1000, 60)])])
def test_mouse(mouse, settings, expected):
    asyncio.run(make(pc.Mouse, **settings).press())
    assert mouse == expected


def test_mouse_drags_in_small_moves_and_always_lets_go(mouse, monkeypatch):
    asyncio.run(make(pc.Mouse, what="drag", toX=110, toY=20).press())
    assert mouse[0] == (2, 0) and mouse[-2:] == [("move", 110, 20), (4, 0)] and len(mouse) == 12
    mouse.clear()
    monkeypatch.setattr(winput, "move_mouse", lambda *_at: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        winput.drag("left", 1, 1)
    assert mouse[-1] == (4, 0)


def test_mouse_place_and_mistakes(mouse):
    shown = Shown()
    asyncio.run(make(pc.Mouse, shown, what="place").press())
    assert shown.look["text"] == "10\n20" and mouse == []
    with pytest.raises(UserError, match="fixed place"):
        make(pc.Mouse, what="move")


class FakeVolume:
    def __init__(self, percent=50, muted=False):
        self.now = percent, muted

    def get(self):
        return self.now

    def set(self, percent=None, muted=None):
        self.now = self.now[0] if percent is None else percent, self.now[1] if muted is None else muted


@pytest.mark.parametrize("before, change, after", [
    ((50, False), ("up", 10), (60, False)), ((95, True), ("up", 10), (100, False)), ((5, False), ("down", 10), (0, False)),
    ((50, True), ("set", 30), (30, True)), ((50, False), ("mute", 0), (50, True)), ((50, True), ("mute", 0), (50, False)), ((7, True), ("look", 0), (7, True))])
def test_volumes(monkeypatch, before, change, after):
    parts = [FakeVolume(*before), FakeVolume(20)]  # a program can have several
    monkeypatch.setattr(pcsound, "_find", lambda what, program: parts)
    assert pcsound.change("program", "x", *change) == after
    if change[0] != "look":
        assert parts[1].now[0] in (after[0], 20)


def test_volume_key(monkeypatch):
    volume, shown = FakeVolume(), Shown()
    monkeypatch.setattr(pcsound, "_find", lambda what, program: [volume])
    asyncio.run(make_and_press(shown))
    assert shown.look["text"] == "Muted" and shown.look["on"]
    monkeypatch.setattr(pcsound, "_find", lambda what, program: [])
    with pytest.raises(UserError, match="isn't playing"):
        pcsound.change("program", "x.exe")
    with pytest.raises(UserError, match="which program"):
        make(pc.PcVolume, what="program")


async def make_and_press(shown):
    from types import SimpleNamespace
    action = make(pc.PcVolume, shown, SimpleNamespace(tasks=set(), failed=None))
    await action.press()
    action.close()


def test_closing(monkeypatch):
    asked = []
    monkeypatch.setattr(windows, "close", lambda program: asked.append(program) or (0 if program == "gone" else 2))
    asyncio.run(make(pc.CloseProgram, program="notepad.exe").press())
    with pytest.raises(UserError, match="gone has no window"):
        asyncio.run(make(pc.CloseProgram, program="gone").press())
    assert asked == ["notepad.exe", "gone"]
    assert [windows.program_name(n) for n in ("Spotify", r'"C:\Apps\Teams.EXE"', "")] == ["spotify.exe", "teams.exe", ""]


# ---- kinds of presses ---------------------------------------------------------------------------------------------------
def page_step(name):
    return [{"action": "page", "settings": {"page": name}}]


ABOUT = {"pages": [page("Main", {"1": key("presses", short=page_step("S"), double=page_step("D"), long=page_step("L")),
                                 "2": key("presses", short=page_step("S")), "3": key("cycle", steps=page_step("S") + page_step("D")),
                                 "4": key("macro", steps=page_step("next"), times=3), "5": key("macro", steps=page_step("next"), times=0)}),
                   page("S"), page("D"), page("L")], "side": {}}


def test_short_double_and_long_presses(monkeypatch):
    monkeypatch.setattr(deck, "LONG_S", 0.15)
    monkeypatch.setattr(deck, "DOUBLE_S", 0.1)

    async def scenario(board):
        async def tap(position="1", hold=0.0):
            board.press(position, True, "Main")
            await asyncio.sleep(hold)
            board.press(position, False)
            await settle()

        await tap()
        assert board.page == "Main"  # it waits for a second press
        await until(lambda: board.page == "S")
        board.go_to("Main")
        await tap()
        await tap()
        await until(lambda: board.page == "D")
        await asyncio.sleep(0.15)
        assert board.page == "D"  # and no short press after it
        board.go_to("Main")
        await tap(hold=0.2)
        assert board.page == "L"
        await asyncio.sleep(0.15)
        assert board.page == "L"
        board.go_to("Main")
        await tap("2")  # nothing for two presses: no waiting
        assert board.page == "S"
        await board.make([ABOUT["pages"][0]["keys"]["1"]], "m")[0].press()  # in a macro

    run_board(scenario, ABOUT)
    with pytest.raises(UserError, match="at least one"):
        Context({"presses": deck.Presses}).check({"action": "presses"})


def test_one_after_another():
    async def scenario(board):
        seen = []
        assert board.keys["Main", "3"].current_look()["icon"] == "arrow-right"
        for _ in range(3):
            await board.press("3", True, "Main")
            seen.append((board.page, board.keys["Main", "3"].look.get("progress")))
        assert seen == [("S", 0.5), ("D", None), ("S", 0.5)]

    run_board(scenario, ABOUT)


def test_a_macro_repeats():
    async def scenario(board):
        turns = []
        board.go_to = turns.append
        await board.press("4", True)
        await until(lambda: len(turns) == 3)
        await asyncio.sleep(0.12)
        assert len(turns) == 3
        await board.press("5", True)
        await until(lambda: len(turns) > 5)
        await board.press("5", True)  # stops it
        await settle()
        done = len(turns)
        await asyncio.sleep(0.12)
        assert len(turns) == done and not board.keys["Main", "5"].look.get("on")
        await asyncio.wait_for(board.make([ABOUT["pages"][0]["keys"]["5"]], "m")[0].press(), 1)  # as a step: once

    run_board(scenario, ABOUT)


def test_switching_layouts():
    layout.save("Other", pages({}))

    async def scenario(board):
        assert board.keys["Main", "1"].base["label"] == "Other"
        assert board.keys["Main", "2"].problem.startswith('there is no layout called "Gone"')
        assert await board.press("1", True) is None
        assert board.layout_name == "Other" == board.cfg["layout"]

    run_board(scenario, pages({"1": key("layout", layout="Other"), "2": key("layout", layout="Gone")}))


def test_stopwatch(monkeypatch):
    class Clock:
        now = 100.0

        @classmethod
        def monotonic(cls):
            return cls.now
    monkeypatch.setattr(sound, "time", Clock)

    async def scenario(board):
        look = board.keys["Main", "1"].look

        async def tap():
            await board.press("1", True)
            await board.press("1", False)
            await settle()
        await tap()
        assert look["text"] == "0:00" and look["on"]
        Clock.now += 65
        await tap()
        assert (look["text"], look["note"]) == ("1:05", "Paused") and "on" not in look
        Clock.now += 500
        await tap()
        Clock.now += 5
        await tap()
        assert look["text"] == "1:10"
        await board.press("1", True)
        await until(lambda: "text" not in look)
        await board.press("1", False)

    run_board(scenario, pages({"1": key("stopwatch")}))


# ---- other places -------------------------------------------------------------------------------------------------------
def test_time_in_other_places():
    summer, winter = datetime(2026, 7, 1, 12, tzinfo=timezone.utc), datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    assert [f"{info.time_in('London', t):%H:%M}" for t in (summer, winter)] == ["13:00", "12:00"]
    assert [f"{info.time_in('Sydney', t):%H:%M}" for t in (summer, winter)] == ["22:00", "23:00"]
    assert f"{info.time_in('Mumbai', winter):%H:%M}" == "17:30"
    for place in info.PLACES:
        info.time_in(place, summer)
    assert info.clock_look(info.time_in("Auckland", summer), place="Auckland") == ("00:00", "Auckland Thu")


def test_weather(monkeypatch):
    asked, shown = [], Shown()

    async def ask(_session, url, **what):
        asked.append((url.split("/")[2], what))
        if "geocoding" in url:
            return {"results": [{"name": "Perth", "country": "United Kingdom", "country_code": "GB", "latitude": 56, "longitude": -3},
                                {"name": "Perth", "country": "Australia", "country_code": "AU", "latitude": -32, "longitude": 116}] if what["name"] == "Perth" else []}
        return {"current": {"temperature_2m": 21.4, "weather_code": 61}}
    monkeypatch.setattr(info.Weather, "_ask", staticmethod(ask))

    async def watch(place):
        await asyncio.wait_for(make(info.Weather, shown, place=place).shown(), 0.1)
    with pytest.raises(TimeoutError):
        asyncio.run(watch("Perth, australia"))
    assert asked[1][1]["latitude"] == -32 and shown.look == {"text": "Perth\n21°", "note": "Light rain"}
    with pytest.raises(UserError, match="no weather for Perth, Mars"):
        asyncio.run(watch("Perth, Mars"))
    assert set(info.SKY.values()) and all(len(word) < 15 for word in info.SKY.values())


# ---- pictures that move, and labels ----------------------------------------------------------------------------------------
def moving(colors=("red", "lime", "blue"), size=(300, 200), time=100):
    out = io.BytesIO()
    frames = [Image.new("RGB", size, c) for c in colors]
    frames[0].save(out, "GIF", save_all=True, append_images=frames[1:], duration=time, loop=0)
    return out.getvalue()


def test_moving_icons(tmp_path, monkeypatch):
    saved = library.save_picture(moving(), tmp_path / "icons" / "party.png")
    assert saved.name == "party.gif" and library.icon_path("party") == saved and "party" in library.icon_names()
    seen = []
    for now in (0, 0.15, 0.25, 0.31):
        monkeypatch.setattr(images.time, "monotonic", lambda now=now: now)
        frame = images.frame_now("party")
        picture = images.draw({"icon": "party", "frame": frame})
        seen.append(max(range(3), key=lambda n: picture.getpixel((96, 96))[n]))
    assert seen == [0, 1, 2, 0]
    assert images.frame_now("rain") is None and images.frame_now("") is None and images.frame_now("nope") is None
    one = library.save_picture(moving(("red",)), tmp_path / "icons" / "still.png")
    assert one.name == "still.png"


def test_a_moving_icon_is_drawn_again_and_again(tmp_path):
    library.save_picture(moving(time=50), tmp_path / "icons" / "party.png")

    async def scenario(board):
        tasks = [asyncio.ensure_future(work) for work in (board._draw(), board._animate())]
        await until(lambda: board.revs["1"] >= 4, 5)
        assert board.revs["2"] == 1
        board.deck.off = True
        await asyncio.sleep(0.2)
        before = board.revs["1"]
        await asyncio.sleep(0.3)
        assert board.revs["1"] == before
        for task in tasks:
            task.cancel()

    run_board(scenario, pages({"1": {"action": "label", "icon": "party"}}))


def ink(picture, color):
    """Rows in which this colour is."""
    data = picture.convert("RGB")
    rows = [y for y in range(data.height) if any(data.getpixel((x, y)) == color for x in range(0, data.width))]
    return (rows[0], rows[-1]) if rows else None


def test_how_labels_look():
    look = {"icon": "rain", "color": "#3498DB", "label": "Hello", "labelColor": "#FF0000"}
    red = (255, 0, 0)
    bottom, top, middle = (ink(images.draw({**look, "labelAt": at}), red) for at in ("bottom", "top", "middle"))
    assert top[1] < middle[0] < middle[1] < bottom[0]
    assert ink(images.draw(look), red) == bottom
    heights = [b - a for a, b in (ink(images.draw({**look, "labelSize": size}), red) for size in ("small", "normal", "large"))]
    assert heights == sorted(heights) and heights[0] < heights[2]
    for name, bad in (("labelAt", "left"), ("labelSize", 3), ("labelColor", "red")):
        with pytest.raises(UserError, match=name):
            layout.check_key({"action": "label", name: bad}, Context({"label": deck.Label}))
    assert clean(deck.Label.fields, {}, Context({})) == {"text": ""}


# ---- found in the review ----------------------------------------------------------------------------------------------------
def test_buttons_swapped_for_the_left_hand(mouse, monkeypatch):
    monkeypatch.setattr(winput._user32, "GetSystemMetrics", lambda n: int(n == 23))
    winput.click("left")
    winput.click("middle")
    assert mouse == [(8, 0), (16, 0), (32, 0), (64, 0)]


def test_a_macro_goes_on_after_switching_the_layout():
    layout.save("Other", pages({}, {}))

    async def scenario(board):
        steps = [{"action": "layout", "settings": {"layout": "Other"}}, {"action": "wait", "settings": {"seconds": 0.05}}, *page_step("next")]
        board._use("test", pages({"1": key("macro", steps=steps, times=0)}, {}), "", afresh=True)
        macro = board.keys["Main", "1"].action
        await board.press("1", True)
        await until(lambda: board.page == "Two")
        assert board.layout_name == "Other"
        await asyncio.wait_for(macro.running, 1)  # and it ends, as its key is gone
        assert board.page == "Two" and not board.errors

    run_board(scenario, pages({}, {}))


def test_a_macro_in_a_macro_repeats_after_switching_the_layout():
    layout.save("Other", pages({}, {}, {}))

    async def scenario(board):
        steps = [{"action": "layout", "settings": {"layout": "Other"}}, {"action": "macro", "settings": {"times": 2, "steps": page_step("next")}}]
        board._use("test", pages({"1": key("macro", steps=steps)}, {}, {}), "", afresh=True)
        names = [p["name"] for p in board.data["pages"]]
        macro = board.keys["Main", "1"].action
        await board.press("1", True)
        await until(lambda: macro.running)
        await asyncio.wait_for(macro.running, 2)
        assert board.page == names[2] and not board.errors

    run_board(scenario, pages({}, {}, {}))


def test_a_playlist_in_a_macro_is_waited_for(monkeypatch):
    opened = []
    monkeypatch.setattr(music, "open_target", opened.append)
    monkeypatch.setattr(windows, "opens", lambda _scheme: False)
    action = make(music.Playlist, link="https://music.apple.com/us/song/a-song/1440806768")
    asyncio.run(asyncio.wait_for(action.press(), 1))  # nor does it stay to say "Press play"
    assert opened == ["https://music.apple.com/us/song/a-song/1440806768"]


@pytest.mark.parametrize("place, latitude", [("London, UK", 51), ("london, Canada", 43), ("London", 51), ("London, england", 51)])
def test_names_of_countries(monkeypatch, place, latitude):
    async def ask(_session, _url, **_what):
        return {"results": [{"name": "London", "country": "United Kingdom", "country_code": "GB", "admin1": "England", "latitude": 51},
                            {"name": "London", "country": "Canada", "country_code": "CA", "latitude": 43}]}
    action = make(info.Weather, place=place)
    monkeypatch.setattr(action, "_ask", ask)
    assert asyncio.run(action._find(None))["latitude"] == latitude


def test_a_damaged_moving_picture_only_spoils_its_own_key(tmp_path):
    whole = moving(tuple("#%02x4080" % n for n in range(0, 250, 10)))
    for part in (0.1, 0.4, 0.7, 0.95):
        (tmp_path / "icons" / "bad.gif").write_bytes(whole[:int(len(whole) * part)])
        images._times.cache_clear()
        with pytest.raises(UserError):
            library.save_picture(whole[:20], tmp_path / "x.png")

        async def scenario(board):
            task = asyncio.ensure_future(board._draw())
            await until(lambda: board.revs["2"] == 1)
            assert not task.done()
            task.cancel()
        run_board(scenario, pages({"1": {"action": "label", "icon": "bad"}, "2": {"action": "label", "label": "Fine"}}))


def test_a_shape_that_moves_does_move(tmp_path):
    frames = []
    for x in (10, 80, 150):
        frame = Image.new("RGBA", (192, 192))
        frame.paste("white", (x, 80, x + 30, 110))
        frames.append(frame)
    out = io.BytesIO()
    frames[0].save(out, "GIF", save_all=True, append_images=frames[1:], duration=100, loop=0, disposal=2)
    library.save_picture(out.getvalue(), tmp_path / "icons" / "dot.png")
    lefts = [images.draw({"icon": "dot", "color": "#FF0000", "frame": n}).crop((0, 20, 192, 180)).convert("L").point(lambda v: 255 * (v > 60)).getbbox()[0] for n in range(3)]
    assert lefts[0] + 25 < lefts[1] and lefts[1] + 25 < lefts[2]


def test_a_small_shape_that_moves_is_made_to_fit(tmp_path):
    frames = []
    for x in (80, 90, 100):
        frame = Image.new("RGBA", (192, 192))
        frame.paste("white", (x, 80, x + 30, 110))
        frames.append(frame)
    out = io.BytesIO()
    frames[0].save(out, "GIF", save_all=True, append_images=frames[1:], duration=100, loop=0, disposal=2)
    (tmp_path / "icons" / "dot.gif").write_bytes(out.getvalue())
    path = tmp_path / "icons" / "dot.gif"
    pictures, plain = images._moving(path, path.stat().st_mtime_ns, 104)
    lefts = [images._shape(p)[0] for p in pictures]
    assert plain and pictures[0].width == 104 and images._shape(pictures[0])[2] > 55 and lefts[0] < lefts[1] < lefts[2]
