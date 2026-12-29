"""Sounds, scenes, timers, volume and macros, on a board with pretend speakers and time that passes at once."""
import asyncio

import pytest

from conftest import VirtualTime, key, make_config, make_wav, pages, run_board, settle
from soundboard import config, layout, library
from soundboard.actions import deck as deck_actions
from soundboard.actions import sound
from soundboard.mixer import RATE

pytestmark = pytest.mark.usefixtures("speakers")
# Each sound has its own length, so a voice tells which file it is
FILES = {"ding.wav": 0.2, "tick.wav": 0.5, "rain.wav": 1.0, "boom.wav": 0.3, "long.wav": 15.0}


@pytest.fixture(autouse=True)
def files(tmp_path):
    for name, seconds in FILES.items():
        make_wav(tmp_path / "sounds" / name, seconds, rate=8000)


@pytest.fixture
def vt(monkeypatch):
    time = VirtualTime()
    monkeypatch.setattr(sound, "asyncio", time)
    monkeypatch.setattr(sound, "time", time)
    monkeypatch.setattr(deck_actions, "asyncio", time)
    return time


def run(scenario, keys, **cfg):
    async def warmed(board):
        for name in FILES:  # decoded beforehand, so that nothing waits for a thread while the clock is turned
            await board.player.clips.get(library.full_path(name))
        await scenario(board)

    run_board(warmed, pages(keys), make_config(layout="test", **cfg))


async def tap(board, position="1"):
    """A short press. Returns what went wrong, if anything."""
    task = board.press(position, True)
    error = await task if task else None
    up = board.press(position, False)
    if up:
        await up
    return error


def which(voice):
    seconds = len(voice.samples) / RATE
    return next(name for name, length in FILES.items() if abs(length - seconds) < 0.01)


def voices(board, speaker="Kitchen"):
    return [which(v) for v in board.player.speakers[speaker].voices.values()]


def history(board, speaker="Kitchen"):
    return [which(v) for v in board.player.speakers[speaker].played]


def fades(board, speaker="Kitchen"):
    return [fade for _vid, fade in board.player.speakers[speaker].stops]


def look(board, position="1"):
    return board.keys["Main", position].current_look(board.player.busy_owners())


def play(mode="shot", files="ding.wav", **more):
    return key("sound", files=files, mode=mode, **more)


# ---- sound ---------------------------------------------------------------------------------------------------------
def test_shot_plays_again_on_every_press():
    async def scenario(board):
        await tap(board)
        await tap(board)
        assert voices(board) == ["ding.wav", "ding.wav"] and not any(v.loop for v in board.player.speakers["Kitchen"].played)
        assert not fades(board)

    run(scenario, {"1": play()})


@pytest.mark.parametrize("mode, loops", [("toggle", False), ("loop", True)])
def test_press_again_to_stop_with_the_keys_own_fade(mode, loops):
    async def scenario(board):
        await tap(board)
        assert voices(board) == ["ding.wav"] and board.player.speakers["Kitchen"].played[0].loop is loops
        assert look(board)["on"] and look(board).get("repeats") is (True if loops else None)
        await tap(board)
        assert not voices(board) and fades(board) == [2000] and not look(board)["on"]
        await tap(board)
        assert voices(board) == ["ding.wav"]

    run(scenario, {"1": play(mode, fade=2)})


def test_hold_plays_while_the_key_is_down():
    async def scenario(board):
        await board.press("1", True)
        assert voices(board) == ["ding.wav"] and board.player.speakers["Kitchen"].played[0].loop
        await board.press("1", False)
        assert not voices(board) and fades(board) == [300]

    run(scenario, {"1": play("hold")})


def test_hold_in_a_macro_plays_once():
    async def scenario(board):
        await tap(board)
        await settle()
        [voice] = board.player.speakers["Kitchen"].played
        assert not voice.loop

    run(scenario, {"1": key("macro", steps=[play("hold")])})


@pytest.mark.parametrize("mode, loops", [("music", True), ("track", False)])
def test_music_fades_out_other_music_but_not_other_sounds(mode, loops):
    async def scenario(board):
        await tap(board, "3")
        await tap(board, "1")
        await tap(board, "2")
        assert sorted(voices(board)) == ["ding.wav", "rain.wav"] and fades(board) == [1500]
        newest = board.player.speakers["Kitchen"].played[-1]
        assert newest.loop is loops and newest.gain == 0 and newest.target == pytest.approx(0.8)  # fades in
        await tap(board, "2")
        assert voices(board) == ["ding.wav"] and fades(board) == [1500, 1500]

    run(scenario, {"1": play(mode, "boom.wav"), "2": play(mode, "rain.wav"), "3": play("loop")})


def test_volume_speaker_and_label():
    async def scenario(board):
        await tap(board)
        [voice] = board.player.speakers["Office"].played
        assert voice.gain == pytest.approx(0.35) and not voices(board)
        assert [j.label for j in board.player.playing()] == ["ding"]
        await tap(board, "2")
        assert board.player.playing()[-1].label == "Wet"

    run(scenario, {"1": play(speaker="Office", volume=35), "2": key("sound", "Wet", files="rain.wav")})


def test_one_of_several_files_is_picked_at_random():
    async def scenario(board):
        for _ in range(40):
            await tap(board)
        assert set(history(board)) == {"ding.wav", "rain.wav"}

    run(scenario, {"1": play(files=["ding.wav", "rain.wav"])})


def test_a_file_that_disappeared_is_reported_on_the_key(files):
    async def scenario(board):
        library.full_path("ding.wav").unlink()
        assert "ding.wav" in await tap(board)
        assert look(board)["bad"] and "ding.wav" in board.errors[-1]["text"]

    run(scenario, {"1": play()})


@pytest.mark.parametrize("speaker, speakers, marks", [
    ("default", None, ()), ("Kitchen", None, ("K",)), ("Office", None, ("up",)), ("all", None, ("all",)),
    ("local", None, ("PC",)), ("random", None, ("?",)), (["Kitchen", "local"], None, ("K", "PC")),
    ("Kitchen", {"Kitchen": {}}, ()), ("local", {"Kitchen": {}}, ("PC",)),
])
def test_keys_show_where_they_play_if_there_is_a_choice(speaker, speakers, marks):
    async def scenario(board):
        assert look(board).get("marks", ()) == marks

    run(scenario, {"1": play(speaker=speaker)}, speakers=speakers or {"Kitchen": {}, "Office": {"mark": "up"}})


# ---- scene ---------------------------------------------------------------------------------------------------------
LAYERS = [
    {"files": "rain.wav"},
    {"files": "ding.wav", "loop": False, "at": 2, "every": 5, "volume": 50},
    {"files": "boom.wav", "loop": False, "speaker": "Office"},
]


def test_a_scene_starts_repeats_and_stops(vt):
    async def scenario(board):
        await tap(board)
        await vt.advance(0)
        assert history(board) == ["rain.wav"] and history(board, "Office") == ["boom.wav"]
        assert board.player.playing()[0].speakers == ["Kitchen", "Office"]
        await vt.advance(1.9)
        assert history(board) == ["rain.wav"]
        await vt.advance(0.2)
        assert history(board) == ["rain.wav", "ding.wav"]
        await vt.advance(5.0)  # again after the sound's length (0.2 s) plus 5 s
        assert len(history(board)) == 2
        await vt.advance(0.2)
        assert history(board) == ["rain.wav", "ding.wav", "ding.wav"]
        assert history(board, "Office") == ["boom.wav"]  # every = 0: once
        await tap(board)
        assert not voices(board) and not voices(board, "Office") and set(fades(board)) == {1500}
        await vt.advance(60)
        assert len(history(board)) == 3 and not board.player.playing()

    run(scenario, {"1": key("scene", layers=LAYERS)})


def test_a_scene_stopped_before_a_late_layer_never_plays_it(vt):
    async def scenario(board):
        await tap(board)
        await vt.advance(1)
        assert look(board)["on"]  # waiting counts as running
        await tap(board)
        await vt.advance(60)
        assert not history(board) and not board.player.playing()

    run(scenario, {"1": key("scene", layers=[{"files": "rain.wav", "at": 10}])})


def test_the_pause_is_drawn_between_every_and_at_most(vt, monkeypatch):
    drawn = []
    monkeypatch.setattr(sound.random, "uniform", lambda a, b: drawn.append((a, b)) or a)

    async def scenario(board):
        await tap(board)
        await vt.advance(0)
        assert sorted(drawn) == [(3, 3), (4, 9)]

    run(scenario, {"1": key("scene", layers=[{"files": "ding.wav", "loop": False, "every": 4, "everyMax": 9},
                                             {"files": "boom.wav", "loop": False, "every": 3}])})


def test_a_layer_that_fails_is_reported(vt):
    async def scenario(board):
        library.full_path("boom.wav").unlink()
        await tap(board)
        await vt.advance(0)
        assert "boom.wav" in board.errors[-1]["text"] and history(board) == ["rain.wav"]

    run(scenario, {"1": key("scene", layers=[{"files": "boom.wav"}, {"files": "rain.wav"}])})


def test_a_layer_that_fails_unexpectedly_is_reported_too(vt, monkeypatch):
    async def scenario(board):
        async def broken(*_args, **_kwargs):
            raise RuntimeError("odd")
        monkeypatch.setattr(board.player, "play", broken)
        await tap(board)
        await vt.advance(0)
        assert "odd" in board.errors[-1]["text"]

    run(scenario, {"1": key("scene", layers=[{"files": "rain.wav"}])})


def test_a_timer_needs_at_least_a_second(vt):
    async def scenario(board):
        assert "at least one second" in board.problems()[0]["message"]

    run(scenario, {"1": key("timer", minutes=0, seconds=0.3)})


# ---- timer ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode, loops", [("shot", False), ("loop", True)])
def test_start_at_skips_into_the_sound(mode, loops):
    """A long track can start part-way, and a repeating one comes back to that point, not to the beginning."""
    async def scenario(board):
        await tap(board)
        [voice] = board.player.speakers["Kitchen"].played
        assert which(voice) == "long.wav" and voice.begin == 6 * RATE and voice.pos == voice.begin and voice.loop is loops

    run(scenario, {"1": play(mode, "long.wav", startAt=6)})


def test_start_at_past_the_end_lands_on_the_last_moment():
    async def scenario(board):
        await tap(board)
        [voice] = board.player.speakers["Kitchen"].played
        assert voice.begin == len(voice.samples) - 1  # not an error, and not the beginning

    run(scenario, {"1": play("shot", "ding.wav", startAt=600)})


def timer(seconds=3, **more):
    return {"1": key("timer", minutes=0, seconds=seconds, **more)}


def test_a_timer_counts_down_rings_and_resets(vt):
    async def scenario(board):
        await tap(board)
        await vt.advance(0)
        assert (look(board)["text"], look(board)["progress"], look(board)["on"]) == ("0:03", 1.0, True)
        await vt.advance(1.05)
        assert look(board)["text"] == "0:02" and look(board)["progress"] == pytest.approx(2 / 3, abs=0.05)
        await vt.advance(1)
        assert look(board)["text"] == "0:01" and not history(board)
        await vt.advance(1)
        assert look(board)["text"] == "0:00" and history(board) == ["ding.wav"]
        assert board.player.speakers["Kitchen"].played[0].gain == pytest.approx(0.8)
        await vt.advance(3.1)
        assert "text" not in look(board) and "progress" not in look(board)

    run(scenario, timer(end="ding.wav"))


def test_pausing_a_timer_keeps_the_clock_and_goes_on_from_there(vt):
    """pressAgain=pause: the key holds what is left, and the next press counts on from it."""
    async def scenario(board):
        await tap(board)
        await vt.advance(4.05)
        assert look(board)["text"] == "0:06"
        await tap(board)  # pause
        assert look(board)["text"] == "0:06" and look(board)["note"] == "Paused" and not look(board)["on"]
        assert not voices(board) and fades(board) == [300]
        await vt.advance(30)  # nothing happens while it is paused
        assert look(board)["text"] == "0:06" and not history(board)[1:]
        await tap(board)  # go on
        await vt.advance(0)
        assert look(board)["text"] == "0:06" and "note" not in look(board) and look(board)["on"]
        # the recording is lined up again, so that it still says zero at zero: 6 s left of a 10 s recording
        assert board.player.speakers["Kitchen"].played[-1].begin == pytest.approx(4.05 * RATE, abs=2)
        await vt.advance(6.05)
        assert look(board)["text"] == "0:00"

    run(scenario, timer(10, during="long.wav", zeroAt=10, pressAgain="pause"))


def test_at_zero_there_is_nothing_to_go_on_with_so_it_starts_over(vt):
    async def scenario(board):
        await tap(board)
        await vt.advance(3.05)
        assert look(board)["text"] == "0:00"
        await tap(board)  # while it is flashing at zero: this one stops it, and puts it back
        assert "text" not in look(board) and "note" not in look(board)
        await tap(board)
        await vt.advance(0)
        assert look(board)["text"] == "0:03"

    run(scenario, timer(during="tick.wav", pressAgain="pause"))


def test_holding_a_paused_timer_puts_it_back_to_the_start(vt):
    async def scenario(board):
        await tap(board)
        await vt.advance(4.05)
        await tap(board)  # pause
        assert look(board)["note"] == "Paused"
        await board.press("1", True)  # and now hold it
        await vt.advance(1.1)
        assert "text" not in look(board) and "note" not in look(board) and not voices(board)
        await board.press("1", False)
        await tap(board)  # starts the whole ten seconds again, not the six that were left
        await vt.advance(0)
        assert look(board)["text"] == "0:10"

    run(scenario, timer(10, during="long.wav", zeroAt=10, pressAgain="pause"))


def test_a_short_press_does_not_put_a_running_timer_back(vt):
    """The hold has to be cancelled by letting go, or every press would reset it a second later."""
    async def scenario(board):
        await tap(board)
        await vt.advance(2.05)
        assert look(board)["text"] == "0:08"
        await vt.advance(1.1)  # a second after the press: still running
        assert look(board)["text"] == "0:07" and look(board)["on"]

    run(scenario, timer(10, pressAgain="pause"))


@pytest.mark.parametrize("seconds, text", [(59, "0:59"), (90, "1:30"), (3600, "1:00:00"), (3725, "1:02:05")])
def test_the_clock_on_the_key(seconds, text):
    assert sound.Timer.clock(seconds) == text


@pytest.mark.parametrize("change", ["removed", "edited"])
def test_the_timers_sound_ends_with_its_key(vt, change):
    async def scenario(board):
        await tap(board)
        await vt.advance(1.5)
        assert voices(board)
        keys = {} if change == "removed" else {"1": {**timer(during="tick.wav")["1"], "label": "New"}}
        layout.save(board.layout_name, pages(keys))
        board.load_layout(board.layout_name)
        assert not voices(board) and fades(board) == [300]

    run(scenario, timer(during="tick.wav"))


def test_press_again_stops_the_timer_and_the_next_press_starts_over(vt):
    async def scenario(board):
        await tap(board)
        await vt.advance(1.5)
        assert history(board) == ["tick.wav"] and board.player.speakers["Kitchen"].played[0].loop
        await tap(board)
        assert not voices(board) and "text" not in look(board) and fades(board) == [300]
        await vt.advance(10)
        assert history(board) == ["tick.wav"]  # no bell later
        await tap(board)
        await vt.advance(0)
        assert look(board)["text"] == "0:03" and voices(board) == ["tick.wav"]

    run(scenario, timer(during="tick.wav", end="ding.wav"))


def test_the_repeating_sound_ends_at_zero(vt):
    async def scenario(board):
        await tap(board)
        await vt.advance(3.01)
        assert voices(board) == ["ding.wav"]  # the fake speaker never finishes a sound by itself

    run(scenario, timer(during="tick.wav", end="ding.wav"))


def test_a_countdown_recording_that_is_shorter_than_the_timer_starts_late(vt):
    """zeroAt=4 in a 10 s timer: the recording starts 6 s in, from its beginning."""
    async def scenario(board):
        await tap(board)
        await vt.advance(5.9)
        assert not history(board)
        await vt.advance(0.2)
        [voice] = board.player.speakers["Kitchen"].played
        assert which(voice) == "long.wav" and voice.begin == 0 and not voice.loop
        await vt.advance(5)
        assert voices(board) == ["long.wav"]  # it goes on after zero

    run(scenario, timer(10, during="long.wav", zeroAt=4))


def test_a_countdown_recording_that_is_longer_than_the_timer_is_skipped_into(vt):
    async def scenario(board):
        await tap(board)
        await vt.advance(0)
        [voice] = board.player.speakers["Kitchen"].played
        assert voice.begin == 7 * RATE and not voice.loop

    run(scenario, timer(5, during="long.wav", zeroAt=12))


def test_stopping_before_the_recording_starts_means_it_never_does(vt):
    async def scenario(board):
        await tap(board)
        await vt.advance(1)
        board.player.tidy()  # the board does this all the time; the waiting timer must survive it
        assert board.player.jobs
        await tap(board)
        await vt.advance(30)
        assert not history(board) and not board.player.playing()

    run(scenario, timer(10, during="long.wav", zeroAt=4))


# ---- volume and stopping ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("change, amount, speaker, expected", [
    ("up", 5, "default", {"Kitchen": 45, "Office": 98, "local": 100}),
    ("up", 5, "Office", {"Kitchen": 40, "Office": 100, "local": 100}),
    ("down", 50, "default", {"Kitchen": 0, "Office": 98, "local": 100}),
    ("set", 12, "all", {"Kitchen": 12, "Office": 12, "local": 100}),
    ("down", 30, "local", {"Kitchen": 40, "Office": 98, "local": 70}),
])
def test_volume_is_clamped_saved_and_applied(vt, change, amount, speaker, expected):
    async def scenario(board):
        assert await tap(board) is None
        await settle()
        saved = config.load()
        now = {n: s["volume"] for n, s in saved["speakers"].items()} | {"local": saved["localVolume"]}
        assert now == expected
        assert {n: s.volume for n, s in board.player.speakers.items()} == expected
        assert look(board)["text"].endswith("%")
        await vt.advance(1.5)
        assert "text" not in look(board)

    run(scenario, {"1": key("volume", change=change, amount=amount, speaker=speaker)},
        speakers={"Kitchen": {"volume": 40}, "Office": {"volume": 98}})


def test_stop_all_sounds_key():
    async def scenario(board):
        await tap(board, "1")
        await tap(board, "2")
        await tap(board, "3")
        assert not voices(board) and not voices(board, "Office") and fades(board) == [2500]

    run(scenario, {"1": play("loop"), "2": play("loop", speaker="Office"), "3": key("stop-sounds", fade=2.5)})


# ---- macros ----------------------------------------------------------------------------------------------------------
STEPS = [play(), {"action": "wait", "settings": {"seconds": 5}}, play(files="boom.wav")]


def test_a_macro_does_its_steps_in_order_and_lights_up(vt):
    async def scenario(board):
        await tap(board)
        await vt.advance(4.9)
        assert history(board) == ["ding.wav"] and look(board)["on"]
        await vt.advance(0.2)
        assert history(board) == ["ding.wav", "boom.wav"]
        board.player.stop_all(0)
        assert not look(board)["on"]

    run(scenario, {"1": key("macro", steps=STEPS)})


def test_press_again_while_a_macro_runs_to_stop_it(vt):
    async def scenario(board):
        await tap(board)
        await vt.advance(1)
        await tap(board)
        await vt.advance(30)
        assert history(board) == ["ding.wav"] and "on" not in board.keys["Main", "1"].look
        await tap(board)
        await vt.advance(30)
        assert history(board) == ["ding.wav", "ding.wav", "boom.wav"]

    run(scenario, {"1": key("macro", steps=STEPS)})


def test_a_macro_inside_a_macro_is_waited_for(vt):
    async def scenario(board):
        await tap(board)
        await vt.advance(4)
        assert not history(board)
        await vt.advance(2)
        assert history(board) == ["ding.wav"]

    inner = {"action": "macro", "settings": {"steps": [{"action": "wait", "settings": {"seconds": 5}}]}}
    run(scenario, {"1": key("macro", steps=[inner, play()])})


def test_a_failing_step_stops_the_macro_and_is_reported(vt):
    async def scenario(board):
        library.full_path("ding.wav").unlink()
        await tap(board)
        await settle()
        assert "ding.wav" in board.errors[-1]["text"] and not history(board) and look(board)["bad"]

    run(scenario, {"1": key("macro", steps=[play(), play(files="boom.wav")])})


def test_random_never_does_the_same_twice_in_a_row():
    async def scenario(board):
        action = board.keys["Main", "1"].action
        picked = []
        for _ in range(60):
            await tap(board)
            picked.append(history(board)[-1])
        assert all(a != b for a, b in zip(picked, picked[1:])) and set(picked) == {"ding.wav", "rain.wav", "boom.wav"}
        assert action.last is not None
        for _ in range(3):
            await tap(board, "2")
        assert history(board)[-3:] == ["tick.wav"] * 3  # with only one choice it has to repeat

    run(scenario, {"1": key("random", steps=[play(), play(files="rain.wav"), play(files="boom.wav")]),
                   "2": key("random", steps=[play(files="tick.wav")])})


def test_a_switch_alternates_and_shows_it():
    async def scenario(board):
        for expected, on in ((["ding.wav"], True), (["ding.wav", "boom.wav"], False), (["ding.wav", "boom.wav", "ding.wav"], True)):
            await tap(board)
            assert history(board) == expected and bool(board.keys["Main", "1"].look.get("on")) is on

    run(scenario, {"1": key("switch", on=[play()], off=[play(files="boom.wav")])})


def test_plugins_can_play_and_run_steps():
    async def scenario(board):
        await board.play("ding.wav", speaker="Office", volume=20, owner="plug")
        await board.run([play(files="boom.wav")])
        assert history(board, "Office") == ["ding.wav"] and history(board) == ["boom.wav"]
        board.stop_sounds(0)
        assert not voices(board) and not voices(board, "Office")

    run(scenario, {})
