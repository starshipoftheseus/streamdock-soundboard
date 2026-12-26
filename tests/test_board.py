"""Pages, presses, layout files that change, broken keys and broken plug-ins."""
import asyncio
import json
from pathlib import Path

import pytest
from PIL import Image

from conftest import StubDeck, folder, key, make_config, make_wav, opens, page, pages, run_board, settle, until
from soundboard import board as boards
from soundboard import images, layout, library, plugins
from soundboard.deck import POSITIONS

pytestmark = pytest.mark.usefixtures("speakers")


def to(page, label=""):
    return key("page", label, page=page)


THREE = pages({"1": to("next"), "2": to("previous"), "3": to("back"), "4": to("Three")},
              {"1": to("next"), "2": to("previous"), "3": to("back")}, {"1": to("next"), "2": to("previous"), "3": to("back")})


async def tap(board, position="1", page=None):
    task = board.press(position, True, page)
    error = await task if task else None
    up = board.press(position, False)
    if up:
        await up
    return error


def voices(board):
    return board.player.speakers["Kitchen"].voices


def the_key(board, position="1", page="Main"):
    return board.keys[page, position]


@pytest.fixture(autouse=True)
def ding(sounds):
    return sounds


# ---- pages -----------------------------------------------------------------------------------------------------------
def test_next_previous_and_back():
    async def scenario(board):
        seen = []
        for position in "1111222":
            await tap(board, position)
            seen.append(board.page)
        assert seen == ["Two", "Three", "Main", "Two", "Main", "Three", "Two"]

    run_board(scenario, THREE)


def test_back_retraces_the_way_and_ends_at_the_first_page():
    async def scenario(board):
        board.go_to("Three")
        board.go_to("Two")
        board.go_to("Two")  # no change, no history
        board.go_to("back")
        assert board.page == "Three"
        board.go_to("back")
        assert board.page == "Main"
        board.go_to("back")
        assert board.page == "Main" and board.history == []
        for _ in range(100):
            board.go_to("next")
        assert len(board.history) <= 21

    run_board(scenario, THREE)


def test_an_unknown_page_says_which_there_are():
    async def scenario(board):
        with pytest.raises(boards.UserError, match="Nowhere.*Main, Two, Three"):
            board.go_to("Nowhere")
        assert board.page == "Main"

    run_board(scenario, THREE)


def test_release_goes_to_the_key_that_was_pressed_even_if_the_page_changed():
    async def scenario(board):
        await board.press("1", True)
        assert voices(board)
        board.go_to("Two")
        await board.press("1", False)
        assert not voices(board)

    run_board(scenario, pages({"1": key("sound", files="ding.wav", mode="hold")}, {"1": to("next")}))


def test_empty_keys_and_stray_releases_do_nothing():
    async def scenario(board):
        assert board.press("9", True) is None and board.press("9", False) is None
        assert board.press("1", False) is None

    run_board(scenario, THREE)


def test_a_press_can_name_a_page_that_is_not_showing():
    async def scenario(board):
        await tap(board, "1", page="Two")  # "next", seen from Main
        assert board.page == "Two"

    run_board(scenario, THREE)


# ---- the screens off -------------------------------------------------------------------------------------------------
def test_the_first_press_only_wakes_a_dark_deck():
    async def scenario(board):
        board.deck.off = True
        board.key_event("1", True)
        assert not board.deck.off
        board.key_event("1", False)
        await settle()
        assert board.page == "Main" and not board.tasks
        board.key_event("1", True)
        board.key_event("1", False)
        await asyncio.gather(*board.tasks)
        assert board.page == "Two"

    run_board(scenario, THREE)


def test_letting_go_of_the_wake_press_does_not_release_a_key_held_from_elsewhere():
    async def scenario(board):
        await board.press("1", True)  # held down through the editor
        board.deck.off = True
        board.key_event("1", True)
        board.key_event("1", False)
        await settle()
        assert voices(board)

    run_board(scenario, pages({"1": key("sound", files="ding.wav", mode="hold")}))


def test_a_release_on_a_dark_deck_does_not_wake_it():
    async def scenario(board):
        board.deck.off = True
        board.key_event("1", False)
        assert board.deck.off and board.page == "Main"

    run_board(scenario, THREE)


def test_the_deck_goes_dark_after_the_set_time(monkeypatch):
    monkeypatch.setattr(boards, "TICK_S", 0.01)

    async def scenario(board):
        await board.start()
        await asyncio.sleep(0.05)
        assert not board.deck.off
        board._last_touch -= 121
        await until(lambda: board.deck.off)
        board.key_event("5", True)
        await asyncio.sleep(0.05)
        assert not board.deck.off  # waking counts as touching

    run_board(scenario, THREE, make_config(layout="test", deckOffMinutes=2))


def test_letting_go_of_a_held_key_still_counts_after_the_deck_went_dark():
    async def scenario(board):
        board.key_event("1", True)
        await asyncio.gather(*board.tasks)
        board.deck.off = True  # the deck-off action on another key, or the timeout
        board.key_event("1", False)
        await asyncio.gather(*board.tasks)
        assert not voices(board)

    run_board(scenario, pages({"1": key("sound", files="ding.wav", mode="hold")}))


# ---- the program in front ------------------------------------------------------------------------------------------
def test_the_page_follows_the_program_in_front(monkeypatch):
    front = [""]
    monkeypatch.setattr(boards, "program_in_front", lambda: front[0])

    def switch(board, program):
        front[0] = program
        board._follow_front_program()
        return board.page

    async def scenario(board):
        assert switch(board, "game.exe") == "Three"
        assert switch(board, "music.exe") == "Two"
        assert switch(board, "editor.exe") == "Main"  # back to where it was before the first of them
        assert switch(board, "music.exe") == "Two"
        board.go_to("Main")
        assert switch(board, "music.exe") == "Main"  # still in front: what was chosen by hand stays
        assert switch(board, "editor.exe") == "Main"

    run_board(scenario, pages({}, {}, {}, apps={"Two": [" Music.EXE "], "Three": ["game.exe"]}))


def test_leaving_the_program_does_not_undo_a_page_chosen_by_hand(monkeypatch):
    front = ["music.exe"]
    monkeypatch.setattr(boards, "program_in_front", lambda: front[0])

    async def scenario(board):
        board._follow_front_program()
        board.go_to("Three")
        front[0] = ""
        board._follow_front_program()
        assert board.page == "Three"

    run_board(scenario, pages({}, {}, {}, apps={"Two": ["music.exe"]}))


def test_without_app_pages_nothing_looks_at_the_programs(monkeypatch):
    monkeypatch.setattr(boards, "program_in_front", lambda: pytest.fail("asked"))

    async def scenario(board):
        board._follow_front_program()

    run_board(scenario, THREE)


# ---- layout files ----------------------------------------------------------------------------------------------------
def watch(monkeypatch):
    monkeypatch.setattr(boards, "TICK_S", 0.01)


def write(data):
    (layout.LAYOUTS / "test.json").write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def test_an_edited_file_is_picked_up_and_a_broken_one_keeps_the_keys(monkeypatch):
    watch(monkeypatch)

    async def scenario(board):
        await board.start()
        first = board.rev
        write(pages({"9": to("next", "New")}))
        await until(lambda: ("Main", "9") in board.keys)
        assert board.rev != first and board.rev == boards.file_revision("test") and list(board.keys) == [("Main", "9")]
        write('{"pages": [')
        await until(lambda: board.layout_problem)
        assert "line 1" in board.layout_problem and list(board.keys) == [("Main", "9")]
        write(pages({"3": to("next")}))
        await until(lambda: ("Main", "3") in board.keys)
        assert board.layout_problem is None

    run_board(scenario, THREE)


def test_starting_with_a_missing_layout_shows_an_empty_page():
    async def scenario(board):
        fresh = boards.Board(make_config(layout="gone"), board.player, StubDeck())
        assert "gone" in fresh.layout_problem and fresh.page_names() == ["Main"]
        assert {page for page, _key in fresh.keys} == {None}  # just the usual side display

    run_board(scenario, THREE)


def test_a_file_that_is_locked_for_a_moment_keeps_the_keys(monkeypatch):
    def locked(*_args, **_kwargs):
        raise PermissionError(13, "used by another process")

    async def scenario(board):
        monkeypatch.setattr(Path, "read_text", locked)
        board.load_layout("test")
        assert board.keys

    run_board(scenario, THREE)


def test_editing_one_key_keeps_what_the_others_are_doing():
    async def scenario(board):
        await tap(board, "1")
        timer, running = the_key(board), the_key(board).action.running
        write(pages({"1": key("timer", minutes=5), "2": to("next", "Changed")}))
        board.load_layout("test")
        await settle()
        assert the_key(board) is timer and not running.done()
        write(pages({"1": key("timer", minutes=6), "2": to("next", "Changed")}))
        board.load_layout("test")
        await settle()
        assert the_key(board) is not timer and running.cancelled()

    run_board(scenario, pages({"1": key("timer", minutes=5), "2": to("next")}))


def test_removing_a_key_stops_what_it_was_doing():
    async def scenario(board):
        await tap(board)
        running = the_key(board).action.running
        write(pages({}))
        board.load_layout("test")
        await settle()
        assert running.cancelled() and not board.keys

    run_board(scenario, pages({"1": key("timer", minutes=5)}))


def test_another_layout_starts_on_its_first_page_with_new_keys():
    async def scenario(board):
        await tap(board)
        running = the_key(board).action.running
        board.go_to("Two")
        layout.save("other", {"pages": [{"name": "Two", "keys": {}}, {"name": "Main", "keys": {"1": key("timer", minutes=5)}}]})
        layout.save("other", {"pages": [{"name": "First", "keys": {}}, {"name": "Two", "keys": {}},
                                        {"name": "Main", "keys": {"1": key("timer", minutes=5)}}]})
        board.load_layout("other")
        await settle()
        assert board.page == "First" and board.history == [] and running.cancelled()
        assert the_key(board).action.running is None and the_key(board).owner.startswith("other\n")

    run_board(scenario, pages({"1": key("timer", minutes=5)}, {}))


def test_when_the_page_on_show_is_removed_the_first_one_is_shown():
    async def scenario(board):
        board.go_to("Two")
        board.go_to("Three")
        write(pages({}, {}))
        board.load_layout("test")
        assert board.page == "Main" and board.history == ["Main", "Two"]

    run_board(scenario, THREE)


# ---- broken keys -----------------------------------------------------------------------------------------------------
def test_a_broken_key_says_why_and_the_others_work():
    async def scenario(board):
        assert [(p["page"], p["key"], p["label"]) for p in board.problems()] == [("Main", "1", "Oops"), (None, "1", "")]
        broken = the_key(board)
        assert broken.current_look()["bad"] and broken.base["icon"] == "speaker"  # still looks like a sound key
        assert "gone.wav" in await tap(board, "1")
        assert "Oops" in board.errors[-1]["text"] and "gone.wav" in board.errors[-1]["text"]
        assert board.press("1", True) is not None and board.press("1", False) is None
        await tap(board, "2")
        assert board.page == "Two"

    run_board(scenario, pages({"1": key("sound", "Oops", files="gone.wav"), "2": to("next")}, {},
                              side={"1": key("nope")}))


def test_a_key_whose_speaker_is_removed_shows_a_problem_and_recovers():
    async def scenario(board):
        assert not board.problems()
        board.configure(make_config(layout="test", speakers={"Kitchen": {}}))
        assert "Office" in board.problems()[0]["message"]
        board.configure(make_config(layout="test", brightness=33))
        assert not board.problems() and board.deck.brightness == 33

    run_board(scenario, pages({"1": key("sound", files="ding.wav", speaker="Office")}))


def test_an_action_that_fails_marks_its_key_for_a_while(monkeypatch):
    monkeypatch.setattr(boards, "ERROR_SHOWN_S", 0.05)

    async def scenario(board):
        library.full_path("ding.wav").unlink()
        await tap(board)
        assert the_key(board).current_look()["bad"]
        board._dirty.clear()
        await until(lambda: board._dirty.is_set())  # asks for a redraw when the mark is due to go
        assert not the_key(board).current_look()["bad"]
        for n in range(30):
            board.error(str(n))
        assert len(board.errors) == 20 and board.errors[-1]["text"] == "29"

    run_board(scenario, pages({"1": key("sound", files="ding.wav")}))


# ---- plug-ins --------------------------------------------------------------------------------------------------------
PLUGIN = """
from soundboard.action import Action


class Press(Action):
    id, name = "press", "Press fails"
    async def press(self):
        raise RuntimeError("boom in press")


class Release(Action):
    id, name = "release", "Release fails"
    async def release(self):
        raise RuntimeError("boom in release")


class Init(Action):
    id, name = "init", "Init fails"
    def __init__(self, *args):
        raise RuntimeError("boom in init")


class Shown(Action):
    id, name = "shown", "Shown fails"
    async def shown(self):
        raise RuntimeError("boom in shown")


class Check(Action):
    id, name = "check", "Check fails"
    @classmethod
    def check(cls, settings):
        raise RuntimeError("boom in check")


class Later(Action):
    id, name = "later", "Fails later"
    async def press(self):
        self.start(self.work())
    async def work(self):
        raise RuntimeError("boom later")


class Picture(Action):
    id, name = "picture", "Odd picture"
    async def press(self):
        self.show(image="not a picture")
"""


def plugin(code, name="bad"):
    folder = plugins.PLUGINS / name
    folder.mkdir(exist_ok=True)
    (folder / "plugin.py").write_text(code, encoding="utf-8")


def uses(*ids):
    return pages({str(n): key(f"bad.{i}") for n, i in enumerate(ids, 1)} | {"15": to("next")}, {})


def test_a_plugin_that_raises_never_breaks_the_board():
    plugin(PLUGIN)

    async def scenario(board):
        await settle()
        assert [p["key"] for p in board.problems()] == ["3", "5"]
        assert any("boom in shown" in e["text"] for e in board.errors)
        assert "boom in press" in await tap(board, "1")
        await tap(board, "2")
        assert "boom in release" in board.errors[-1]["text"]
        assert "boom in init" in await tap(board, "3")
        await tap(board, "6")
        await settle()
        assert "boom later" in board.errors[-1]["text"]
        await tap(board, "15")
        assert board.page == "Two"

    run_board(scenario, uses("press", "release", "init", "shown", "check", "later"))


def test_a_picture_that_cannot_be_drawn_marks_only_that_key():
    plugin(PLUGIN)

    async def scenario(board):
        await board.start()
        await until(lambda: len(board.deck.pictures) == 18)
        before = dict(board.revs)
        await tap(board)
        await until(lambda: board.revs["1"] > before["1"])
        assert [p for p in POSITIONS if board.revs[p] != before[p]] == ["1"]

    run_board(scenario, uses("picture"))


def test_reloading_plugins_uses_the_new_code():
    plugin('from soundboard.action import Action\nclass A(Action):\n id, name = "a", "A"\n'
           ' async def press(self): self.app.go_to("Two")\n')

    async def scenario(board):
        await tap(board)
        assert board.page == "Two"
        builtin = the_key(board, "15")
        board.go_to("Main")
        plugin('from soundboard.action import Action\nclass A(Action):\n id, name = "a", "A"\n'
               ' async def press(self): self.app.error("new code")\n')
        board.reload_plugins()
        await tap(board)
        assert board.page == "Main" and board.errors[-1]["text"] == "new code"
        assert the_key(board, "15") is builtin  # built-in keys carry on
        plugin("def broken(:\n")
        board.reload_plugins()
        assert board.plugin_problems[0]["plugin"] == "bad" and "bad.a" in board.problems()[0]["message"]
        await tap(board, "15")
        assert board.page == "Two"

    run_board(scenario, uses("a"))


def test_a_plugin_that_fails_in_close_does_not_stop_a_reload():
    plugin('from soundboard.action import Action\nclass A(Action):\n id, name = "a", "A"\n'
           ' def close(self): raise RuntimeError("boom in close")\n')

    async def scenario(board):
        a = the_key(board).action
        write(pages({"2": to("next")}, {}))
        try:
            board.load_layout("test")
            assert ("Main", "2") in board.keys
        finally:
            a.close = lambda: None

    run_board(scenario, uses("a"))


def test_a_plugin_whose_shown_is_not_async_does_not_break_the_page():
    plugin('from soundboard.action import Action\nclass A(Action):\n id, name = "a", "A"\n'
           ' def shown(self): pass\n')

    async def scenario(board):
        assert board.page == "Main"

    run_board(scenario, uses("a"))


def test_a_key_with_a_number_as_label_does_not_stop_the_others_being_drawn():
    async def scenario(board):
        assert board.problems()[0]["message"] == '"label" must be text.'
        await board.start()
        await until(lambda: len(board.deck.pictures) == 18, 0.5)

    run_board(scenario, pages({"1": {"action": "label", "label": 5}, "2": to("next")}))


# ---- drawing ---------------------------------------------------------------------------------------------------------
def test_only_what_changes_is_drawn_again(monkeypatch):
    watch(monkeypatch)

    async def scenario(board):
        await board.start()
        await until(lambda: len(board.deck.pictures) == 18)
        assert set(board.revs.values()) == {1}
        await tap(board, "1")  # starts a sound: the key lights up
        await until(lambda: board.revs["1"] == 2)
        assert board._looks["1"]["on"] and board.revs["2"] == 1
        voices(board).clear()  # it ends by itself
        await until(lambda: board.revs["1"] == 3)
        assert not board._looks["1"]["on"] and not board.player.jobs

    run_board(scenario, pages({"1": key("sound", files="ding.wav"), "2": to("next")}))


def test_a_macro_key_lights_up_for_sounds_of_its_steps():
    async def scenario(board):
        await tap(board)
        await settle()
        assert the_key(board).current_look(board.player.busy_owners())["on"]

    run_board(scenario, pages({"1": key("macro", steps=[key("sound", files="ding.wav")])}))


def test_side_keys_that_show_things_run_on_every_page():
    async def scenario(board):
        side = [board.keys[None, p] for p in "12"]
        await settle()
        assert side[0].look["text"] == "Main" and side[0].look["note"] == "1 of 2"
        board.go_to("Two")
        await until(lambda: side[0].look["text"] == "Two")
        await board.press("1", True, "Main")
        await until(lambda: side[1].look.get("text") == "ding")
        assert side[1].look["note"] == "Kitchen" and side[1].look["on"]
        board.player.stop_all(0)
        await until(lambda: "text" not in side[1].look)

    run_board(scenario, pages({"1": key("sound", files="ding.wav")}, {}, side={"1": key("page-name"), "2": key("now-playing")}))


def test_keys_of_hidden_pages_do_not_run():
    async def scenario(board):
        hidden = board.keys["Two", "1"]
        assert hidden._shown is None
        board.go_to("Two")
        shown = hidden._shown
        assert shown
        board.go_to("Main")
        await settle()
        assert hidden._shown is None and shown.cancelled()

    run_board(scenario, pages({}, {"1": key("page-name")}))


def test_brightness_and_screens_off_keys(monkeypatch):
    from soundboard import config
    from soundboard.actions import deck as deck_actions
    from conftest import VirtualTime
    vt = VirtualTime()
    monkeypatch.setattr(deck_actions, "asyncio", vt)

    async def scenario(board):
        for position, expected in (("1", 80), ("1", 100), ("2", 75), ("3", 5), ("4", 42)):
            await tap(board, position)
            assert board.deck.brightness == expected == config.load()["brightness"]
        task = board.press("5", True)
        await vt.advance(0.4)
        assert not board.deck.off
        await vt.advance(0.2)
        assert board.deck.off and task.done()

    run_board(scenario, pages({"1": key("brightness", change="up", amount=20), "2": key("brightness", change="down", amount=25),
                               "3": key("brightness", change="down", amount=100), "4": key("brightness", change="set", amount=42),
                               "5": key("deck-off")}))


def test_stopping_the_board_ends_everything():
    async def scenario(board):
        await board.start()
        await tap(board)
        running = the_key(board).action.running
        await board.stop()
        await settle()
        assert board.deck.stopped and running.cancelled()
        assert all(t.done() for t in board.tasks) and all(s.shut for s in board.player.speakers.values())

    run_board(scenario, pages({"1": key("timer", minutes=5)}))


def test_the_server_starts_again_rather_than_run_half(monkeypatch):
    codes = []
    monkeypatch.setattr(boards.os, "_exit", codes.append)

    async def broken():
        raise RuntimeError("bug")

    asyncio.run(boards.Board._forever(broken()))
    assert codes == [1]


# ---- keys on every page ----------------------------------------------------------------------------------------------
def book(*made, every=None, side=None):
    return {"pages": list(made), **({"everyPage": every} if every else {}), "side": side or {}}


def looks(board, position="1"):
    """What the key at this position of the page on show looks like."""
    return board.key_at(board.page, position).current_look(board.player.busy_owners())


EVERY = book(page("Main"), page("Two", {"2": key("label", "Own")}), page("Three"),
             every={"1": key("timer", minutes=5), "2": key("sound", files="ding.wav", mode="loop"),
                    "3": key("switch", on=[key("sound", files="ding.wav")]), "4": key("page-name")})


def test_keys_of_every_page_are_shown_everywhere_but_the_pages_own_go_first():
    async def scenario(board):
        for name in ("Main", "Two", "Three"):
            board.go_to(name)
            assert [board.key_at(name, p).page for p in "134"] == ["*"] * 3
        assert board.key_at("Main", "2").page == "*" and board.key_at("Two", "2").page == "Two"
        assert board.key_at("Main", "5") is None

    run_board(scenario, EVERY)


def test_a_key_of_every_page_is_one_key_and_keeps_its_state():
    async def scenario(board):
        for position in "123":
            await tap(board, position)
        same = [board.key_at("Main", p) for p in "123"]
        running = same[0].action.running
        board.go_to("Three")
        await settle()
        assert [board.key_at("Three", p) for p in "123"] == same
        assert not running.done() and looks(board, "1")["text"] == "5:00"
        assert looks(board, "2")["on"] and looks(board, "3")["on"]
        await tap(board, "2")  # the loop started on the first page is stopped from here
        assert not board.player.playing(same[1].owner)
        await tap(board, "1")
        await settle()
        assert running.cancelled()

    run_board(scenario, EVERY)


def test_a_live_key_of_every_page_runs_once_and_stops_when_covered():
    async def scenario(board):
        live = board.keys["*", "1"]
        shown = live._shown
        assert shown
        board.go_to("Two")
        assert live._shown is shown  # carries on, not started again
        board.go_to("Three")  # which has a key of its own there
        await settle()
        assert live._shown is None and shown.cancelled()
        board.go_to("Main")
        assert live._shown

    run_board(scenario, book(page("Main"), page("Two"), page("Three", {"1": key("label")}), every={"1": key("page-name")}))


def test_a_broken_key_of_every_page_is_one_problem():
    async def scenario(board):
        assert [(p["page"], p["key"]) for p in board.problems()] == [("*", "1")]

    run_board(scenario, book(page("Main"), page("Two"), every={"1": key("nope")}))


# ---- folders ---------------------------------------------------------------------------------------------------------
NESTED = book(page("Main", {"1": opens("Box")}), page("Two", {"1": opens("Box"), "2": to("Box")}),
              folder("Box", {"1": opens("Deeper"), "2": to("next"), "3": to("previous")}), folder("Deeper"),
              page("Three"))


@pytest.mark.parametrize("target, expected", [("next", "Three"), ("previous", "Main")])
def test_next_and_previous_skip_folders_and_start_from_where_the_folder_was_opened(target, expected):
    async def scenario(board):
        board.go_to("Two")
        board.go_to("Box")
        board.go_to("Deeper")
        board.go_to(target)
        assert board.page == expected

    run_board(scenario, NESTED)


def test_going_round_the_pages_never_stops_at_a_folder():
    async def scenario(board):
        seen = []
        for _ in range(4):
            board.go_to("next")
            seen.append(board.page)
        assert seen == ["Two", "Three", "Main", "Two"]

    run_board(scenario, NESTED)


def test_back_leads_out_of_nested_folders_the_way_they_were_entered():
    async def scenario(board):
        board.go_to("Two")
        await tap(board)  # Box
        await tap(board)  # Deeper
        await tap(board, "15")  # the Back key it was given
        assert board.page == "Box"
        await tap(board, "15")
        assert board.page == "Two"

    run_board(scenario, NESTED)


def test_back_without_a_history_goes_to_where_the_folder_is_opened_from():
    async def scenario(board):
        board.go_to("Deeper")
        board.history.clear()
        board.go_to("back")
        assert board.page == "Box"
        board.history.clear()
        board.go_to("back")
        assert board.page == "Main"
        assert board.where("back", "Deeper") == "Box"  # asked about a page that isn't showing

    run_board(scenario, NESTED)


def test_back_from_a_folder_that_nothing_opens_goes_to_the_first_page():
    async def scenario(board):
        board.go_to("Lost")
        board.history.clear()
        board.go_to("back")
        assert board.page == "Main"

    run_board(scenario, book(page("Main"), folder("Lost")))


def test_folders_that_contain_themselves_or_each_other_can_be_drawn_and_left():
    async def scenario(board):
        await board.start()
        await until(lambda: len(board.deck.pictures) == 18)
        for name in ("A", "A", "B", "A"):
            board.go_to(name)
            await settle()
        for name in board.page_names():
            for position in layout.KEYS:
                if found := board.key_at(name, position):
                    assert images.draw(found.current_look())
        for _ in range(3):
            board.go_to("back")
        assert board.page == "Main" and not board.problems()

    run_board(scenario, book(page("Main", {"1": opens("A", "inside")}),
                             folder("A", {"1": opens("A", "inside"), "2": opens("B", "inside")}),
                             folder("B", {"1": opens("A", "inside")})))


def test_a_folder_key_is_lit_while_something_in_it_plays():
    async def scenario(board):
        assert not looks(board)["on"]
        await tap(board, "1", page="Box")
        assert looks(board)["on"] and not looks(board, "2")["on"]
        board.stop_sounds(0)
        assert not looks(board)["on"]

    run_board(scenario, book(page("Main", {"1": opens("Box"), "2": opens("Box 2")}),
                             folder("Box", {"1": key("sound", files="ding.wav", mode="loop")}), folder("Box 2")))


def test_a_folder_key_shows_its_name_and_what_is_inside_only_if_asked():
    async def scenario(board):
        icon, inside, renamed, unnamed = (looks(board, p) for p in "1234")
        assert icon["label"] == "Box" and icon["icon"] == "folder" and icon["folder"] and not icon["inside"]
        assert inside["inside"] == [("rain", "#FF0000"), ("folder", "#5DADE2")]  # without the Back key
        assert renamed["label"] == "Mine" and renamed["icon"] == "rain" and unnamed["label"] == ""

    run_board(scenario, book(page("Main", {"1": opens("Box"), "2": opens("Box", "inside"),
                                           "3": opens("Box", label="Mine", icon="rain"), "4": opens("Box", label="")}),
                             folder("Box", {"1": {"action": "label", "icon": "rain", "color": "#FF0000"},
                                            "2": opens("Other"), "3": to("back")}),
                             folder("Other")))


def test_a_change_in_a_folder_changes_the_picture_of_the_key_that_opens_it():
    def data(icon):
        return book(page("Main", {"1": opens("Box", "inside")}), folder("Box", {"1": {"action": "label", "icon": icon}}))

    async def scenario(board):
        await board.start()
        await until(lambda: len(board.deck.pictures) == 18)
        before = board.pictures["1"]
        write(data("speaker"))
        board.load_layout("test")
        await until(lambda: board.pictures["1"] is not before)
        assert board.pictures["1"].tobytes() != before.tobytes()

    Image.new("RGBA", (96, 96), "red").save(library.ICONS / "speaker.png")
    run_board(scenario, data("rain"))


@pytest.mark.parametrize("target", ["Nowhere", "Two"])
def test_a_key_for_a_missing_folder_says_so(target):
    async def scenario(board):
        [problem] = board.problems()
        assert f'no folder called "{target}"' in problem["message"] and "Box" in problem["message"]
        assert looks(board)["bad"]
        await tap(board)
        assert board.page == "Main"

    run_board(scenario, book(page("Main", {"1": opens(target)}), page("Two"), folder("Box")))


def test_the_folder_on_show_is_removed_from_the_file():
    async def scenario(board):
        board.go_to("Two")
        board.go_to("Box")
        board.go_to("Deeper")
        write(book(page("Main", {"1": opens("Box")}), page("Two"), folder("Box")))
        board.load_layout("test")
        assert board.page == "Main" and board.history == ["Main", "Two", "Box"]
        board.go_to("back")
        assert board.page == "Box"

    run_board(scenario, NESTED)


def test_the_page_names_of_folders_and_pages():
    async def scenario(board):
        side = board.keys[None, "1"]
        for name, note in (("Main", "1 of 2"), ("Box", "Folder"), ("Two", "2 of 2")):
            board.go_to(name)
            await until(lambda: side.look.get("text") == name)
            assert side.look["note"] == note

    run_board(scenario, book(page("Main"), folder("Box"), page("Two"), side={"1": key("page-name")}))


def test_one_page_with_a_folder_has_no_page_number():
    async def scenario(board):
        await settle()
        assert "note" not in board.keys[None, "1"].look

    run_board(scenario, book(page("Main"), folder("Box"), side={"1": key("page-name")}))


def test_a_program_in_front_can_open_a_folder(monkeypatch):
    front = [""]
    monkeypatch.setattr(boards, "program_in_front", lambda: front[0])

    async def scenario(board):
        for program, expected in (("game.exe", "Box"), ("", "Main")):
            front[0] = program
            board._follow_front_program()
            assert board.page == expected

    run_board(scenario, book(page("Main"), folder("Box", apps=["game.exe"])))


@pytest.mark.parametrize("first", [folder("Box"), folder("Main")], ids=["Box", "Main"])
def test_the_deck_never_starts_in_a_folder_named_otherwise_than_main(first):
    async def scenario(board):
        assert board.page == "Start"

    run_board(scenario, book(first, page("Start")))


@pytest.mark.parametrize("data", [book(page("Start"), page("Main")), book(folder("Main"), page("Start"))],
                         ids=["a page", "a folder"])
def test_the_first_page_is_the_start_page(data):
    async def scenario(board):
        assert board.page == "Start"

    run_board(scenario, data)


def test_a_folder_is_not_lit_by_another_with_a_similar_name():
    async def scenario(board):
        await tap(board, "1", page="Box|2")
        assert not looks(board)["on"]

    run_board(scenario, book(page("Main", {"1": opens("Box")}), folder("Box"),
                             folder("Box|2", {"1": key("sound", files="ding.wav", mode="loop")})))


# ---- the labels of page keys -----------------------------------------------------------------------------------------
def test_page_keys_say_where_they_lead():
    async def scenario(board):
        got = {p: (look.get("label"), look["icon"]) for p in "1234567" for look in [looks(board, p)]}
        assert got == {"1": ("Two", "arrow-right"), "2": ("Three", "arrow-left"), "3": ("Back", "arrow-left"),
                       "4": ("", "arrow-right"), "5": ("Mine", "arrow-right"), "6": ("", "arrow-right"),
                       "7": ("Three", "rain")}
        board.go_to("Two")
        assert looks(board)["label"] == "Three"  # "next", seen from here

    nav = {"1": to("next"), "2": to("previous"), "3": to("back"), "4": {**to("next"), "label": ""},
           "5": to("next", "Mine"), "6": to("Main"), "7": {**to("Three"), "icon": "rain"}}
    run_board(scenario, book(page("Main", nav), page("Two", {"1": to("next")}), page("Three")))


# ---- held keys and keys that start to work ---------------------------------------------------------------------------
def test_a_held_key_is_released_even_if_it_was_removed_meanwhile():
    async def scenario(board):
        await board.press("1", True)
        write(pages({}))
        board.load_layout("test")
        await board.press("1", False)
        assert not voices(board)

    run_board(scenario, pages({"1": key("sound", files="ding.wav", mode="hold")}))


def test_two_presses_of_one_position_from_different_pages_are_both_released():
    """A key held on the deck while the command line or an AI presses the same number on another page."""
    async def scenario(board):
        await board.press("1", True)
        await board.press("1", True, "Two")
        for _ in range(2):
            if up := board.press("1", False):
                await up
        assert not voices(board)

    run_board(scenario, pages({"1": key("sound", files="ding.wav", mode="hold")}, {"1": key("label")}))


def test_a_key_recovers_when_its_sound_appears_and_the_others_carry_on(monkeypatch):
    watch(monkeypatch)

    async def scenario(board):
        await board.start()
        await tap(board, "2")
        running = the_key(board, "2").action.running
        assert board.problems()
        make_wav(library.SOUNDS / "late.wav")
        await until(lambda: not board.problems())
        assert the_key(board, "2").action.running is running and not running.done()

    run_board(scenario, pages({"1": key("sound", files="late.wav"), "2": key("timer", minutes=5)}))


def test_a_layout_named_in_other_capitals_is_the_same_layout():
    async def scenario(board):
        assert board.layout_name == "test" and ("Main", "1") in board.keys
        timer = the_key(board)
        board.load_layout("TEST")
        assert board.layout_name == "test" and the_key(board) is timer

    layout.save("test", pages({"1": key("timer", minutes=5)}))
    run_board(scenario, pages({"1": key("timer", minutes=5)}), make_config(layout="TEST"))


def test_a_layout_that_was_locked_is_read_as_soon_as_it_is_free(monkeypatch):
    watch(monkeypatch)
    real, locked = Path.read_bytes, [True]

    def read(path):
        if locked[0] and path.name == "test.json":
            raise PermissionError(13, "used by another process")
        return real(path)

    async def scenario(board):
        await board.start()
        write(pages({"9": to("next")}))
        monkeypatch.setattr(Path, "read_bytes", read)
        await until(lambda: board.layout_problem)
        assert "can't be read now" in board.layout_problem and ("Main", "1") in board.keys
        locked[0] = False
        await until(lambda: ("Main", "9") in board.keys)
        assert board.layout_problem is None

    run_board(scenario, THREE)


def test_quick_page_changes_leave_the_right_pictures_on_the_deck():
    async def scenario(board):
        await board.start()
        for n in range(60):
            board.go_to("next")
            if n % 3 == 0:
                await asyncio.sleep(0.005)
        board.go_to("Two")

        def drawn():
            return all(board.deck.pictures.get(p) is not None and
                       board.deck.pictures[p].tobytes() == images.draw(board._look_of(p, set()), p.startswith("s")).tobytes()
                       for p in POSITIONS)

        await until(drawn, 5)

    run_board(scenario, pages({"1": key("label", "one")}, {"2": key("label", "two")}, {"3": key("label", "three")}))
